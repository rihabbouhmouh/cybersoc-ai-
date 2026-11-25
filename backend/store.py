"""SQL store: one implementation for SQLite (tests, zero-setup demo) and PostgreSQL (real use).

Rules this module keeps:
  * every public method is one transaction (all or nothing)
  * a decision is taken inside decision_scope(): the proposal row is locked (SELECT ... FOR UPDATE
    on PostgreSQL, write lock on SQLite), so two people cannot decide the same action at once
  * audit entries are only ever added, never changed (the database also refuses changes)
"""
import json
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Iterator, Optional, TypeVar

from pydantic import BaseModel
from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from contracts.hashing import compute_proposal_hash
from contracts.models import (
    ActionDecision,
    ActionExecutionResult,
    ActionProposal,
    ActionStatus,
    AlertEvent,
    ErrorCode,
    Evidence,
    Incident,
    IncidentStatus,
    InvestigationMode,
    InvestigationRequest,
    Severity,
)

from .api.models import InvestigationJob
from .db import models as m
from .db.engine import is_memory_sqlite
from .db.migrate import MIGRATE_HINT, is_up_to_date
from .errors import ApiError
from .ids import new_id
from .runner import InvestigationRunner, MockRunner

DEFAULT_MODEL_ID = "qwen-soc-v1"  # example value from the agreement
CLOSED_STATUSES = {IncidentStatus.resolved, IncidentStatus.closed}

T = TypeVar("T", bound=BaseModel)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _dump(model: BaseModel) -> dict:
    return json.loads(model.model_dump_json())


def _load(cls: type[T], payload: dict) -> T:
    # JSON mode: Student 3's strict models only accept ISO date strings from JSON.
    return cls.model_validate_json(json.dumps(payload))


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


class SqlStore:
    def __init__(self, engine: Engine, clock: Callable[[], datetime] = _utc_now,
                 runner: Optional[InvestigationRunner] = None):
        self.engine = engine
        self.clock = clock
        self.runner = runner or MockRunner()
        self._sessions = sessionmaker(engine, expire_on_commit=False)
        # One shared connection (in-memory SQLite) cannot be used by two threads at once.
        self._mutex = threading.RLock() if is_memory_sqlite(engine) else None

    # ---- basics ------------------------------------------------------------
    def now(self) -> datetime:
        return self.clock()

    @contextmanager
    def session(self) -> Iterator[Session]:
        """One transaction: committed on success, rolled back on any error."""
        if self._mutex:
            self._mutex.acquire()
        try:
            with self._sessions() as session:
                try:
                    yield session
                    session.commit()
                except BaseException:
                    session.rollback()
                    raise
        finally:
            if self._mutex:
                self._mutex.release()

    def ping(self) -> bool:
        try:
            with self.session() as s:
                s.execute(select(1))
            return True
        except SQLAlchemyError:
            return False

    def check_schema(self) -> None:
        """Fail early, with the fix, when the database has not been migrated."""
        try:
            ok = is_up_to_date(self.engine)
        except SQLAlchemyError as exc:
            raise RuntimeError(
                f"Cannot use the database ({type(exc).__name__}). Is it running? Check DATABASE_URL."
            ) from None
        if not ok:
            raise RuntimeError(f"Database schema is missing or out of date. {MIGRATE_HINT}")

    # ---- audit (append-only) -------------------------------------------------
    def _audit(self, s: Session, event_type: str, actor: str, subject_id: str, outcome: str,
               correlation_id: str, details: Optional[dict[str, Any]] = None) -> None:
        s.add(m.AuditRow(audit_event_id=new_id("audit"), event_type=event_type, actor=actor,
                         subject_id=subject_id, outcome=outcome, correlation_id=correlation_id,
                         at=self.now(), details=details or {}))

    def list_audit(self, subject_id: Optional[str] = None) -> list[AuditEvent]:
        with self.session() as s:
            stmt = select(m.AuditRow).order_by(m.AuditRow.seq)
            if subject_id is not None:
                stmt = stmt.where(m.AuditRow.subject_id == subject_id)
            return [AuditEvent(r.audit_event_id, r.event_type, r.actor, r.subject_id, r.outcome,
                               r.correlation_id, r.at, r.details) for r in s.scalars(stmt)]

    # ---- incidents -----------------------------------------------------------
    @staticmethod
    def _put_incident(s: Session, incident: Incident, *, new: bool = False) -> None:
        values = dict(
            status=incident.status.value, severity=incident.severity.value, title=incident.title,
            created_at=incident.created_at, updated_at=incident.updated_at,
            current_investigation_id=incident.current_investigation_id, payload=_dump(incident),
        )
        if new:
            s.add(m.IncidentRow(incident_id=incident.incident_id, **values))
        else:
            row = s.get(m.IncidentRow, incident.incident_id)
            for key, value in values.items():
                setattr(row, key, value)

    def get_incident(self, incident_id: str) -> Incident:
        with self.session() as s:
            row = s.get(m.IncidentRow, incident_id)
            if row is None:
                raise ApiError(404, ErrorCode.NOT_FOUND, "Incident not found")
            return _load(Incident, row.payload)

    def update_incident(self, incident_id: str, **changes: Any) -> Incident:
        with self.session() as s:
            row = s.get(m.IncidentRow, incident_id, with_for_update=True)
            if row is None:
                raise ApiError(404, ErrorCode.NOT_FOUND, "Incident not found")
            incident = _load(Incident, row.payload).model_copy(update={"updated_at": self.now(), **changes})
            self._put_incident(s, incident)
            return incident

    def list_incidents(self, status: Optional[IncidentStatus], severity: Optional[Severity],
                       offset: int, limit: int) -> tuple[list[Incident], Optional[str]]:
        with self.session() as s:
            stmt = select(m.IncidentRow)
            if status is not None:
                stmt = stmt.where(m.IncidentRow.status == status.value)
            if severity is not None:
                stmt = stmt.where(m.IncidentRow.severity == severity.value)
            stmt = stmt.order_by(m.IncidentRow.created_at.desc(), m.IncidentRow.incident_id.desc())
            rows = list(s.scalars(stmt.offset(offset).limit(limit + 1)))  # one extra row: is there a next page?
            items = [_load(Incident, r.payload) for r in rows[:limit]]
            return items, (str(offset + limit) if len(rows) > limit else None)

    # ---- alerts ----------------------------------------------------------------
    def add_alert(self, event: AlertEvent) -> tuple[str, str, bool]:
        """Returns (alert_id, incident_id, created). A repeated (source, external_id) changes nothing."""
        for _ in range(2):  # a concurrent duplicate can lose the race once: read what the winner stored
            try:
                with self.session() as s:
                    existing = s.scalars(select(m.AlertRow).where(
                        m.AlertRow.source == event.source.value,
                        m.AlertRow.external_id == event.alert.external_id)).first()
                    if existing is not None:
                        return existing.alert_id, existing.incident_id, False
                    alert_id, incident_id = new_id("alr"), new_id("inc")
                    now = self.now()
                    incident = Incident(
                        correlation_id=event.correlation_id, trace_id=event.trace_id,
                        incident_id=incident_id, created_at=now, updated_at=now,
                        status=IncidentStatus.new, severity=event.alert.severity, title=event.alert.title,
                        alert_ids=[event.event_id],  # agreement example: event ids (open question with the team)
                    )
                    self._put_incident(s, incident, new=True)
                    s.flush()
                    s.add(m.AlertRow(alert_id=alert_id, event_id=event.event_id, source=event.source.value,
                                     external_id=event.alert.external_id, incident_id=incident_id,
                                     received_at=now, payload=_dump(event)))
                    self._audit(s, "alert.received", "wazuh-intake", alert_id, "accepted",
                                event.correlation_id, {"incident_id": incident_id})
                    return alert_id, incident_id, True
            except IntegrityError:
                continue
        raise ApiError(409, ErrorCode.CONFLICT, "This event_id is already used by a different alert")

    # ---- evidence ----------------------------------------------------------------
    def list_evidence(self, incident_id: str) -> list[Evidence]:
        with self.session() as s:
            rows = s.scalars(select(m.EvidenceRow).where(m.EvidenceRow.incident_id == incident_id)
                             .order_by(m.EvidenceRow.row_id))
            return [_load(Evidence, r.payload) for r in rows]

    def add_evidence(self, incident_id: str, items: list[Evidence]) -> None:
        with self.session() as s:
            if s.get(m.IncidentRow, incident_id) is None:
                raise ApiError(404, ErrorCode.NOT_FOUND, "Incident not found")
            self._insert_evidence(s, incident_id, items)

    @staticmethod
    def _insert_evidence(s: Session, incident_id: str, items: list[Evidence]) -> None:
        for item in items:
            s.add(m.EvidenceRow(evidence_id=item.evidence_id, incident_id=incident_id,
                                retrieved_at=item.retrieved_at, payload=_dump(item)))

    # ---- proposals -----------------------------------------------------------------
    @staticmethod
    def _insert_proposal(s: Session, proposal: ActionProposal) -> ActionProposal:
        """Stamp the approval hash and store the proposal. After this the database keeps it frozen."""
        stamped = proposal.model_copy(update={"proposal_hash": compute_proposal_hash(proposal)})
        s.add(m.ProposalRow(
            action_id=stamped.action_id, incident_id=stamped.incident_id,
            action_type=stamped.action_type.value, parameters=stamped.parameters.model_dump(mode="json"),
            expires_at=stamped.expires_at, proposal_hash=stamped.proposal_hash or "",
            status=stamped.status.value, payload=_dump(stamped)))
        return stamped

    def save_proposal(self, proposal: ActionProposal) -> ActionProposal:
        with self.session() as s:
            return self._insert_proposal(s, proposal)

    def get_proposal(self, action_id: str) -> Optional[ActionProposal]:
        with self.session() as s:
            row = s.get(m.ProposalRow, action_id)
            return _load(ActionProposal, row.payload) if row is not None else None

    def get_action_view(self, action_id: str) -> tuple[ActionProposal, Optional[ActionDecision],
                                                     Optional[ActionExecutionResult]]:
        with self.session() as s:
            row = s.get(m.ProposalRow, action_id)
            if row is None:
                raise ApiError(404, ErrorCode.NOT_FOUND, "Action not found")
            decision = s.scalars(select(m.DecisionRow).where(m.DecisionRow.action_id == action_id)).first()
            execution = s.scalars(select(m.ExecutionRow).where(m.ExecutionRow.action_id == action_id)).first()
            return (
                _load(ActionProposal, row.payload),
                _load(ActionDecision, decision.stored_payload) if decision is not None else None,
                _load(ActionExecutionResult, execution.payload) if execution is not None else None,
            )

    # ---- investigations --------------------------------------------------------------
    def get_job(self, job_id: str) -> InvestigationJob:
        with self.session() as s:
            row = s.get(m.JobRow, job_id)
            if row is None:
                raise ApiError(404, ErrorCode.NOT_FOUND, "Investigation not found")
            return _load(InvestigationJob, row.payload)

    def start_investigation(self, incident_id: str, key: str, mode: InvestigationMode,
                            model_id: Optional[str], requested_by: str,
                            correlation_id: str) -> InvestigationJob:
        for _ in range(2):  # the same key sent twice at the same moment: the loser reads the winner's job
            try:
                with self.session() as s:
                    row = s.get(m.IncidentRow, incident_id, with_for_update=True)
                    if row is None:
                        raise ApiError(404, ErrorCode.NOT_FOUND, "Incident not found")
                    done = s.get(m.IdempotencyRow, (incident_id, key))
                    if done is not None:
                        return _load(InvestigationJob, s.get(m.JobRow, done.job_id).payload)
                    incident = _load(Incident, row.payload)
                    if incident.status in CLOSED_STATUSES:
                        raise ApiError(409, ErrorCode.CONFLICT, "Incident is already resolved or closed")

                    now = self.now()
                    request = InvestigationRequest(
                        correlation_id=correlation_id, investigation_id=new_id("inv"),
                        incident_id=incident_id, alert_ids=incident.alert_ids, requested_at=now,
                        mode=mode, model_id=model_id or DEFAULT_MODEL_ID, requested_by=requested_by)
                    self._audit(s, "investigation.requested", requested_by, request.investigation_id,
                                "accepted", correlation_id, {"incident_id": incident_id, "mode": mode.value})

                    stored = {r.event_id: _load(AlertEvent, r.payload) for r in s.scalars(
                        select(m.AlertRow).where(m.AlertRow.event_id.in_(incident.alert_ids)))}
                    alerts = [stored[i] for i in incident.alert_ids if i in stored]
                    outcome = self.runner.run(request, alerts, now)  # Step 6: async, with WebSocket events
                    result = outcome.result

                    job = InvestigationJob(correlation_id=correlation_id, job_id=request.investigation_id,
                                           incident_id=incident_id, status=result.status, result=result)
                    s.add(m.JobRow(job_id=job.job_id, incident_id=incident_id, status=job.status.value,
                                   created_at=now, payload=_dump(job)))
                    s.flush()
                    s.add(m.IdempotencyRow(incident_id=incident_id, key=key, job_id=job.job_id, created_at=now))
                    self._insert_evidence(s, incident_id, outcome.evidence)
                    for proposal in outcome.proposals:
                        self._insert_proposal(s, proposal)
                    new_status = IncidentStatus.awaiting_approval if outcome.proposals else IncidentStatus.resolved
                    self._put_incident(s, incident.model_copy(update={
                        "status": new_status, "current_investigation_id": job.job_id, "updated_at": now}))
                    return job
            except IntegrityError:
                continue
        raise ApiError(409, ErrorCode.CONFLICT, "Could not start the investigation, please try again")

    # ---- decisions ---------------------------------------------------------------------
    @contextmanager
    def decision_scope(self, action_id: str) -> Iterator["DecisionScope"]:
        """Everything about deciding one action happens here, with the proposal row locked.

        When the caller refuses with an ApiError, what was staged on purpose (the refusal's
        audit entry, an expiry mark) is still committed. Any other error rolls everything back."""
        if self._mutex:
            self._mutex.acquire()
        try:
            with self._sessions() as session:
                row = session.execute(select(m.ProposalRow).where(m.ProposalRow.action_id == action_id)
                                      .with_for_update()).scalar_one_or_none()
                scope = DecisionScope(self, session, action_id, row)
                try:
                    yield scope
                except ApiError:
                    session.commit()
                    raise
                except BaseException:
                    session.rollback()
                    raise
                else:
                    session.commit()
        finally:
            if self._mutex:
                self._mutex.release()


class DecisionScope:
    """What the security gate may do while it holds the lock on one action."""

    def __init__(self, store: SqlStore, session: Session, action_id: str, row: Optional[m.ProposalRow]):
        self._store, self._s, self.action_id, self._row = store, session, action_id, row
        self.proposal: Optional[ActionProposal] = _load(ActionProposal, row.payload) if row is not None else None

    def previous(self, decision_id: str) -> Optional[tuple[ActionDecision, ActionDecision]]:
        """(as received, as stored) when this decision_id was already used."""
        row = self._s.get(m.DecisionRow, decision_id)
        if row is None:
            return None
        return _load(ActionDecision, row.received_payload), _load(ActionDecision, row.stored_payload)

    def audit(self, event_type: str, actor: str, outcome: str, correlation_id: str,
              details: Optional[dict[str, Any]] = None) -> None:
        self._store._audit(self._s, event_type, actor, self.action_id, outcome, correlation_id, details)

    def _set_status(self, status: ActionStatus) -> None:
        assert self._row is not None and self.proposal is not None
        self.proposal = self.proposal.model_copy(update={"status": status})
        self._row.status = status.value
        self._row.payload = _dump(self.proposal)

    def mark_expired(self) -> None:
        self._set_status(ActionStatus.expired)

    def record(self, received: ActionDecision, stored: ActionDecision, new_status: ActionStatus,
               actor: str, correlation_id: str) -> None:
        self._s.add(m.DecisionRow(
            decision_id=received.decision_id, action_id=self.action_id, proposal_hash=received.proposal_hash,
            decision=stored.decision.value, approved_by=stored.approved_by, decided_at=stored.decided_at,
            received_payload=_dump(received), stored_payload=_dump(stored)))
        try:
            self._s.flush()
        except IntegrityError:
            # The database is the last line of defence: one decision per action, and the hash must
            # match the stored proposal. Reaching this means someone got past the checks above.
            self._s.rollback()
            self.audit("action.decision.refused", actor, "refused", correlation_id,
                       {"reason": ErrorCode.ACTION_ALREADY_DECIDED.value})
            raise ApiError(409, ErrorCode.ACTION_ALREADY_DECIDED,
                           "The decision could not be recorded: the action was already decided or changed") from None
        self._set_status(new_status)
        self.audit("action.decision.recorded", actor, "accepted", correlation_id,
                   {"decision": stored.decision.value, "proposal_hash": received.proposal_hash})

    def touch_incident(self, status: IncidentStatus) -> None:
        assert self.proposal is not None
        row = self._s.get(m.IncidentRow, self.proposal.incident_id, with_for_update=True)
        if row is not None:
            incident = _load(Incident, row.payload).model_copy(update={"status": status, "updated_at": self._store.now()})
            self._store._put_incident(self._s, incident)
