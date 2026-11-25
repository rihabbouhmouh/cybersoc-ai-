"""In-memory store used by the skeleton. Step 5 replaces it with PostgreSQL.

All mutations happen under self.lock (FastAPI runs sync routes in a thread pool).
Audit entries are append-only.
"""
import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from contracts.hashing import compute_proposal_hash
from contracts.models import (
    ActionDecision,
    ActionExecutionResult,
    ActionProposal,
    AlertEvent,
    Evidence,
    ErrorCode,
    Incident,
    IncidentStatus,
    InvestigationMode,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    Severity,
)

from .api.models import InvestigationJob
from .errors import ApiError
from .ids import new_id
from .runner import InvestigationRunner, MockRunner

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"
DEFAULT_MODEL_ID = "qwen-soc-v1"  # example value from the agreement
CLOSED_STATUSES = {IncidentStatus.resolved, IncidentStatus.closed}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class AuditEvent:
    audit_event_id: str
    event_type: str  # for example action.decision.recorded
    actor: str
    subject_id: str
    outcome: str  # accepted | refused
    correlation_id: str
    at: datetime
    details: dict[str, Any] = field(default_factory=dict)


class InMemoryStore:
    def __init__(self, clock: Callable[[], datetime] = _utc_now,
                 runner: Optional[InvestigationRunner] = None):
        self.clock = clock
        self.runner = runner or MockRunner()
        self.lock = threading.RLock()
        self.events: dict[str, AlertEvent] = {}                 # by event_id
        self.alert_index: dict[tuple[str, str], tuple[str, str]] = {}  # (source, external_id) -> (alert_id, incident_id)
        self.incidents: dict[str, Incident] = {}
        self.jobs: dict[str, InvestigationJob] = {}
        self.idempotency: dict[tuple[str, str], str] = {}       # (incident_id, key) -> job_id
        self.evidence: dict[str, list[Evidence]] = {}           # by incident_id
        self.proposals: dict[str, ActionProposal] = {}          # by action_id (always with proposal_hash)
        self.decision_inputs: dict[str, ActionDecision] = {}    # as received, by decision_id
        self.decisions: dict[str, ActionDecision] = {}          # as stored (server time), by action_id
        self.decision_by_id: dict[str, ActionDecision] = {}
        self.executions: dict[str, ActionExecutionResult] = {}  # by action_id (Step 7)
        self.audit_log: list[AuditEvent] = []

    # ---- helpers ---------------------------------------------------------
    def now(self) -> datetime:
        return self.clock()

    def add_audit(self, event_type: str, actor: str, subject_id: str, outcome: str,
                  correlation_id: str, details: Optional[dict[str, Any]] = None) -> AuditEvent:
        event = AuditEvent(new_id("audit"), event_type, actor, subject_id, outcome,
                           correlation_id, self.now(), details or {})
        self.audit_log.append(event)
        return event

    def touch(self, incident: Incident, **changes) -> Incident:
        updated = incident.model_copy(update={"updated_at": self.now(), **changes})
        self.incidents[incident.incident_id] = updated
        return updated

    def store_proposal(self, proposal: ActionProposal) -> ActionProposal:
        stamped = proposal.model_copy(update={"proposal_hash": compute_proposal_hash(proposal)})
        self.proposals[stamped.action_id] = stamped
        return stamped

    # ---- alerts ----------------------------------------------------------
    def add_alert(self, event: AlertEvent) -> tuple[str, str, bool]:
        """Returns (alert_id, incident_id, created). A repeated (source, external_id) is a no-op."""
        with self.lock:
            key = (event.source.value, event.alert.external_id)
            if key in self.alert_index:
                alert_id, incident_id = self.alert_index[key]
                return alert_id, incident_id, False
            alert_id, incident_id = new_id("alr"), new_id("inc")
            self.alert_index[key] = (alert_id, incident_id)
            self.events[event.event_id] = event
            now = self.now()
            self.incidents[incident_id] = Incident(
                correlation_id=event.correlation_id, trace_id=event.trace_id,
                incident_id=incident_id, created_at=now, updated_at=now,
                status=IncidentStatus.new, severity=event.alert.severity,
                title=event.alert.title,
                alert_ids=[event.event_id],  # agreement example: event ids (open question with the team)
            )
            self.add_audit("alert.received", "wazuh-intake", alert_id, "accepted", event.correlation_id,
                           {"incident_id": incident_id})
            return alert_id, incident_id, True

    # ---- incidents -------------------------------------------------------
    def list_incidents(self, status: Optional[IncidentStatus], severity: Optional[Severity],
                       offset: int, limit: int) -> tuple[list[Incident], Optional[str]]:
        with self.lock:
            rows = [i for i in self.incidents.values()
                    if (status is None or i.status == status)
                    and (severity is None or i.severity == severity)]
        rows.sort(key=lambda i: (i.created_at, i.incident_id), reverse=True)
        page = rows[offset: offset + limit]
        next_cursor = str(offset + limit) if offset + limit < len(rows) else None
        return page, next_cursor

    def get_incident(self, incident_id: str) -> Incident:
        incident = self.incidents.get(incident_id)
        if incident is None:
            raise ApiError(404, ErrorCode.NOT_FOUND, "Incident not found")
        return incident

    # ---- investigations --------------------------------------------------
    def start_investigation(self, incident_id: str, key: str, mode: InvestigationMode,
                            model_id: Optional[str], requested_by: str,
                            correlation_id: str) -> InvestigationJob:
        with self.lock:
            incident = self.get_incident(incident_id)
            replay = self.idempotency.get((incident_id, key))
            if replay is not None:
                return self.jobs[replay]
            if incident.status in CLOSED_STATUSES:
                raise ApiError(409, ErrorCode.CONFLICT, "Incident is already resolved or closed")
            request = InvestigationRequest(
                correlation_id=correlation_id, investigation_id=new_id("inv"),
                incident_id=incident_id, alert_ids=incident.alert_ids,
                requested_at=self.now(), mode=mode,
                model_id=model_id or DEFAULT_MODEL_ID, requested_by=requested_by,
            )
            self.add_audit("investigation.requested", requested_by, request.investigation_id,
                           "accepted", correlation_id, {"incident_id": incident_id, "mode": mode.value})
            alerts = [self.events[a] for a in incident.alert_ids if a in self.events]
            outcome = self.runner.run(request, alerts, self.now())  # Step 6: async, with WebSocket events
            result = outcome.result
            self.evidence[incident_id] = self.evidence.get(incident_id, []) + outcome.evidence
            for proposal in outcome.proposals:
                self.store_proposal(proposal)
            job = InvestigationJob(correlation_id=correlation_id, job_id=request.investigation_id,
                                   incident_id=incident_id, status=result.status, result=result)
            self.jobs[job.job_id] = job
            self.idempotency[(incident_id, key)] = job.job_id
            new_status = IncidentStatus.awaiting_approval if outcome.proposals else IncidentStatus.resolved
            self.touch(incident, status=new_status, current_investigation_id=job.job_id)
            return job

    def get_job(self, job_id: str) -> InvestigationJob:
        job = self.jobs.get(job_id)
        if job is None:
            raise ApiError(404, ErrorCode.NOT_FOUND, "Investigation not found")
        return job

    # ---- demo data -------------------------------------------------------
    @classmethod
    def seeded(cls, clock: Callable[[], datetime] = _utc_now,
               runner: Optional[InvestigationRunner] = None) -> "InMemoryStore":
        """Demo data built from contracts/examples, so UI work can start immediately."""
        def load(name: str) -> dict:
            return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))

        store = cls(clock=clock, runner=runner)
        now = clock()
        event = AlertEvent.model_validate(load("alert_event.json"))
        store.events[event.event_id] = event
        store.alert_index[(event.source.value, event.alert.external_id)] = ("alr-seed-001", "inc-001")
        incident = load("incident.json") | {
            "created_at": now - timedelta(minutes=5), "updated_at": now,
            "status": "awaiting_approval",
        }
        store.incidents["inc-001"] = Incident.model_validate(incident)
        result = InvestigationResult.model_validate(load("investigation_result.json") | {
            "completed_at": now - timedelta(minutes=1)})
        store.jobs["inv-001"] = InvestigationJob(
            correlation_id=result.correlation_id, job_id="inv-001", incident_id="inc-001",
            status=result.status, result=result)
        store.evidence["inc-001"] = [Evidence.model_validate(load("evidence.json") | {"retrieved_at": now})]
        proposal = ActionProposal.model_validate(load("action_proposal.json") | {
            "expires_at": now + timedelta(hours=1)})
        store.store_proposal(proposal)
        return store
