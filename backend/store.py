"""SQL store: one implementation for SQLite (tests, zero-setup demo) and PostgreSQL (real use).

Rules this module keeps:
  * every public method is one transaction (all or nothing)
  * a decision is taken inside decision_scope(): the proposal row is locked (SELECT ... FOR UPDATE
    on PostgreSQL, write lock on SQLite), so two people cannot decide the same action at once
  * audit entries are only ever added, never changed (the database also refuses changes)
"""
import hashlib
import json
import secrets
import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterator, Optional, TypeVar

from pydantic import BaseModel
from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from contracts.events import validate_payload
from contracts.hashing import compute_proposal_hash
from contracts.models import (
    ActionDecision,
    ActionExecutionResult,
    ActionProposal,
    ActionStatus,
    AlertEvent,
    DecisionType,
    ErrorCode,
    Evidence,
    Incident,
    IncidentStatus,
    InvestigationMode,
    InvestigationRequest,
    InvestigationStatus,
    Severity,
    WsEvent,
)

from .api.models import InvestigationJob
from .db import models as m
from .db.engine import is_memory_sqlite
from .db.errors import explain_connection_problem, explain_schema_state
from .db.migrate import MIGRATE_HINT, current_revision, head_revision
from .errors import ApiError
from .ids import new_id
from .runner import RunOutcome, check_outcome

DEFAULT_MODEL_ID = "qwen-soc-v1"  # example value from the agreement
CLOSED_STATUSES = {IncidentStatus.resolved, IncidentStatus.closed}
TICKET_TTL_SECONDS = 30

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
    def __init__(self, engine: Engine, clock: Callable[[], datetime] = _utc_now):
        self.engine = engine
        self.clock = clock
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
        """Fail early, with the fix, when the database cannot be used or has not been migrated."""
        try:
            current, head = current_revision(self.engine), head_revision()
        except SQLAlchemyError as exc:
            raise RuntimeError(self._explain_connection_error(exc)) from None
        if current != head:
            raise RuntimeError(explain_schema_state(current, head, MIGRATE_HINT))

    def _explain_connection_error(self, exc: SQLAlchemyError) -> str:
        """A message that says what is wrong and what to check. The password is never shown."""
        url = self.engine.url
        return explain_connection_problem(
            str(getattr(exc, "orig", exc)), host=url.host, port=url.port, user=url.username,
            database=url.database, error_name=type(exc).__name__)

    # ---- audit (append-only) -------------------------------------------------
    def _audit(self, s: Session, event_type: str, actor: str, subject_id: str, outcome: str,
               correlation_id: str, details: Optional[dict[str, Any]] = None,
               audit_event_id: Optional[str] = None) -> str:
        """Returns the audit_event_id used (generated here unless the caller needs to know it in
        advance, for example to put it in an ActionExecutionResult before the row exists)."""
        audit_event_id = audit_event_id or new_id("audit")
        s.add(m.AuditRow(audit_event_id=audit_event_id, event_type=event_type, actor=actor,
                         subject_id=subject_id, outcome=outcome, correlation_id=correlation_id,
                         at=self.now(), details=details or {}))
        return audit_event_id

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

    def add_evidence(self, incident_id: str, items: list[Evidence]) -> int:
        """Stores evidence for an incident. Returns how many items were new."""
        with self.session() as s:
            # The incident row is locked, so two writers cannot both decide "not stored yet" for the same id.
            if s.get(m.IncidentRow, incident_id, with_for_update=True) is None:
                raise ApiError(404, ErrorCode.NOT_FOUND, "Incident not found")
            return self._insert_evidence(s, incident_id, items)

    @staticmethod
    def _insert_evidence(s: Session, incident_id: str, items: list[Evidence]) -> int:
        """Idempotent: an evidence id that this incident already holds is kept as it was stored (first
        one wins: stored evidence is a record of what was shown, it is never rewritten). The same id in
        another incident is fine. The caller holds the incident row lock. Returns the number inserted."""
        wanted = {item.evidence_id for item in items}
        if not wanted:
            return 0
        have = set(s.scalars(select(m.EvidenceRow.evidence_id).where(
            m.EvidenceRow.incident_id == incident_id, m.EvidenceRow.evidence_id.in_(wanted))))
        inserted = 0
        for item in items:
            if item.evidence_id in have:  # stored earlier, or repeated inside this same list
                continue
            have.add(item.evidence_id)
            s.add(m.EvidenceRow(evidence_id=item.evidence_id, incident_id=incident_id,
                                retrieved_at=item.retrieved_at, payload=_dump(item)))
            inserted += 1
        return inserted

    # ---- proposals -----------------------------------------------------------------
    @staticmethod
    def _insert_proposal(s: Session, proposal: ActionProposal,
                         investigation_id: Optional[str] = None) -> ActionProposal:
        """Stamp the approval hash and store the proposal. After this the database keeps it frozen.
        investigation_id (needs_review) records which job proposed it, so the Security Gate can
        later tell whether that investigation still needs a human review; left null for a proposal
        not tied to a tracked investigation (for example one a test inserts directly)."""
        stamped = proposal.model_copy(update={"proposal_hash": compute_proposal_hash(proposal)})
        s.add(m.ProposalRow(
            action_id=stamped.action_id, incident_id=stamped.incident_id,
            action_type=stamped.action_type.value, parameters=stamped.parameters.model_dump(mode="json"),
            expires_at=stamped.expires_at, proposal_hash=stamped.proposal_hash or "",
            status=stamped.status.value, payload=_dump(stamped), investigation_id=investigation_id))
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

    # ---- live events ---------------------------------------------------------------
    def _append_event(self, s: Session, incident_id: str, event_type: str, payload: dict, correlation_id: str) -> WsEvent:
        """Adds an event to the incident's log inside the caller's transaction (so it exists only if
        the change it announces was committed). The incident row is locked: two writers cannot take
        the same sequence number, and the unique constraint is the backstop."""
        payload = validate_payload(event_type, payload)
        s.execute(select(m.IncidentRow.incident_id).where(m.IncidentRow.incident_id == incident_id).with_for_update())
        sequence = (s.scalar(select(func.max(m.EventRow.sequence)).where(m.EventRow.incident_id == incident_id)) or 0) + 1
        event = WsEvent(correlation_id=correlation_id, event_id=new_id("live"), type=event_type,
                        occurred_at=self.now(), incident_id=incident_id, sequence=sequence, payload=payload)
        s.add(m.EventRow(event_id=event.event_id, incident_id=incident_id, sequence=sequence, type=event_type,
                         occurred_at=event.occurred_at, correlation_id=correlation_id, payload=payload))
        s.flush()
        return event

    def emit(self, incident_id: str, event_type: str, payload: dict, correlation_id: str) -> WsEvent:
        with self.session() as s:
            return self._append_event(s, incident_id, event_type, payload, correlation_id)

    def list_events(self, incident_id: str, after_sequence: int = 0, limit: int = 200) -> list[WsEvent]:
        with self.session() as s:
            rows = s.scalars(select(m.EventRow).where(m.EventRow.incident_id == incident_id,
                                                      m.EventRow.sequence > after_sequence)
                             .order_by(m.EventRow.sequence).limit(limit))
            return [WsEvent(correlation_id=r.correlation_id, event_id=r.event_id, type=r.type,
                            occurred_at=r.occurred_at, incident_id=r.incident_id, sequence=r.sequence,
                            payload=r.payload) for r in rows]

    def _set_incident_status(self, s: Session, incident: Incident, status: IncidentStatus, correlation_id: str,
                             **changes: Any) -> Incident:
        updated = incident.model_copy(update={"status": status, "updated_at": self.now(), **changes})
        self._put_incident(s, updated)
        if status != incident.status:
            self._append_event(s, incident.incident_id, "incident.status_changed", {"status": status.value}, correlation_id)
        return updated

    # ---- WebSocket tickets -----------------------------------------------------------
    @staticmethod
    def _ticket_hash(ticket: str) -> str:
        return hashlib.sha256(ticket.encode("utf-8")).hexdigest()

    def create_ws_ticket(self, user_id: str, role: str) -> tuple[str, int]:
        """A random one-use ticket that lets one WebSocket connect within TICKET_TTL_SECONDS.
        Only its hash is stored. (The agreement: never put long-lived tokens in a URL.)"""
        ticket = secrets.token_urlsafe(32)
        now = self.now()
        with self.session() as s:
            s.execute(delete(m.TicketRow).where(m.TicketRow.expires_at < now - timedelta(hours=1)))
            s.add(m.TicketRow(ticket_hash=self._ticket_hash(ticket), user_id=user_id, role=role,
                              expires_at=now + timedelta(seconds=TICKET_TTL_SECONDS)))
        return ticket, TICKET_TTL_SECONDS

    def consume_ws_ticket(self, ticket: str) -> Optional[tuple[str, str]]:
        """(user_id, role) if the ticket is valid, unused and unexpired. It can never be used again."""
        if not ticket or len(ticket) > 200:
            return None
        digest, now = self._ticket_hash(ticket), self.now()
        with self.session() as s:
            result = s.execute(update(m.TicketRow).where(
                m.TicketRow.ticket_hash == digest, m.TicketRow.used_at.is_(None), m.TicketRow.expires_at > now,
            ).values(used_at=now))
            if result.rowcount != 1:
                return None
            row = s.get(m.TicketRow, digest)
            return row.user_id, row.role

    # ---- users (Step 8) -----------------------------------------------------------------
    def get_user(self, user_id: str) -> Optional[tuple[str, str, bool]]:
        """(user_id, role, is_active) for a real, existing user id; None if no such user.
        Called on every authenticated request, so the role and is_active it returns are always
        the current database value -- never cached, never trusted from the token."""
        with self.session() as s:
            row = s.get(m.UserRow, user_id)
            if row is None:
                return None
            return row.user_id, row.role, row.is_active

    def get_user_by_username(self, username: str) -> Optional[tuple[str, str, str, bool]]:
        """(user_id, password_hash, role, is_active) for login; None if no such username."""
        with self.session() as s:
            row = s.scalar(select(m.UserRow).where(m.UserRow.username == username))
            if row is None:
                return None
            return row.user_id, row.password_hash, row.role, row.is_active

    def list_action_views(self, incident_id: str) -> list[tuple[ActionProposal, Optional[ActionDecision],
                                                              Optional[ActionExecutionResult]]]:
        """Every proposal of the incident, whichever investigation made it, newest approval window first."""
        with self.session() as s:
            rows = list(s.scalars(select(m.ProposalRow).where(m.ProposalRow.incident_id == incident_id)
                                  .order_by(m.ProposalRow.expires_at.desc(), m.ProposalRow.action_id)))
            ids = [r.action_id for r in rows]
            decisions = {r.action_id: _load(ActionDecision, r.stored_payload) for r in s.scalars(
                select(m.DecisionRow).where(m.DecisionRow.action_id.in_(ids)))} if ids else {}
            executions = {r.action_id: _load(ActionExecutionResult, r.payload) for r in s.scalars(
                select(m.ExecutionRow).where(m.ExecutionRow.action_id.in_(ids)))} if ids else {}
            return [(_load(ActionProposal, r.payload), decisions.get(r.action_id), executions.get(r.action_id))
                    for r in rows]

    # ---- sandbox execution (Step 7, agreement section 9) ----------------------------------
    def claim_execution(self, action_id: str, correlation_id: str) -> Optional[tuple[ActionProposal, str]]:
        """Re-checks the policy at execution time and, if everything still holds, reserves the one
        and only execution of this action: no other call (even concurrent, even a restart recovery)
        can claim it again. Returns (proposal, execution_id) to run, or None when there is nothing
        to execute: the action does not exist, is not approved, its approval window has since
        closed, or it was already claimed by an earlier attempt. Never runs the sandbox adapter
        itself: it only reserves the right to, under the proposal row's lock."""
        with self.session() as s:
            row = s.get(m.ProposalRow, action_id, with_for_update=True)
            if row is None:
                return None
            proposal = _load(ActionProposal, row.payload)
            if proposal.status != ActionStatus.approved:
                return None  # already executing/executed, rejected, expired, or never decided
            decision_row = s.scalars(select(m.DecisionRow).where(m.DecisionRow.action_id == action_id)).first()
            if decision_row is None or decision_row.decision != DecisionType.approved.value:
                return None  # defensive: status says approved but there is no matching decision
            if s.scalars(select(m.ExecutionRow.execution_id).where(m.ExecutionRow.action_id == action_id)).first():
                return None  # a concurrent caller already claimed it
            now = self.now()
            if now >= proposal.expires_at:
                # The approval window closed between approval and execution: refuse, record why,
                # and leave the proposal's status alone (it stays "approved"; gate.decide already
                # distinguishes "approved" from "executed" for the human-facing history).
                self._audit(s, "action.execution.refused", "system", action_id, "refused",
                           correlation_id, {"reason": ErrorCode.ACTION_EXPIRED.value})
                return None

            execution_id = new_id("exe")
            audit_id = self._audit(s, "action.execution.started", "system", action_id, "accepted",
                                   correlation_id, {"action_type": proposal.action_type.value})
            execution = ActionExecutionResult(
                correlation_id=correlation_id, execution_id=execution_id, action_id=action_id,
                status=ActionStatus.executing, environment="sandbox", started_at=now,
                executor="sandbox", audit_event_id=audit_id)
            s.add(m.ExecutionRow(execution_id=execution_id, action_id=action_id,
                                 status=execution.status.value, started_at=now, payload=_dump(execution)))
            try:
                s.flush()
            except IntegrityError:
                # The unique action_executions.action_id constraint is the backstop: someone else
                # won the race between the SELECT above and this INSERT.
                return None
            executing = proposal.model_copy(update={"status": ActionStatus.executing})
            row.status, row.payload = executing.status.value, _dump(executing)
            self._append_event(s, proposal.incident_id, "action.execution.started",
                               {"action_id": action_id, "action_type": proposal.action_type.value}, correlation_id)
            return proposal, execution_id

    def complete_execution(self, action_id: str, execution_id: str, *, succeeded: bool, detail: str,
                           correlation_id: str, reason: Optional[str] = None) -> bool:
        """Last transaction of one sandbox execution: records the outcome, updates the proposal's
        status, appends a live event and an audit entry, and resolves the incident once every one of
        its approved actions has succeeded (never on a failure: a failed action needs a human to
        look at it, so the incident stays "responding"). A result for an execution that is no longer
        "executing" (already recovered as interrupted, for example) changes nothing and returns False."""
        with self.session() as s:
            exec_row = s.get(m.ExecutionRow, execution_id, with_for_update=True)
            if exec_row is None or exec_row.status != ActionStatus.executing.value:
                return False
            proposal_row = s.get(m.ProposalRow, action_id, with_for_update=True)
            if proposal_row is None:
                return False
            proposal = _load(ActionProposal, proposal_row.payload)
            execution = _load(ActionExecutionResult, exec_row.payload)
            now = self.now()
            new_status = ActionStatus.succeeded if succeeded else ActionStatus.failed
            event_type = f"action.execution.{'succeeded' if succeeded else 'failed'}"
            reason = reason or "adapter_error"
            audit_id = self._audit(
                s, event_type, "system", action_id, "accepted" if succeeded else "refused", correlation_id,
                {"detail": detail} if succeeded else {"reason": reason})
            execution = execution.model_copy(update={
                "status": new_status, "finished_at": now, "audit_event_id": audit_id,
                "detail": detail[:200] if succeeded and detail else execution.detail,
            })
            exec_row.status, exec_row.payload = new_status.value, _dump(execution)
            proposal_row.status = new_status.value
            proposal_row.payload = _dump(proposal.model_copy(update={"status": new_status}))
            if succeeded:
                self._append_event(s, proposal.incident_id, event_type,
                                   {"action_id": action_id, "detail": detail[:500] or "-"}, correlation_id)
            else:
                self._append_event(s, proposal.incident_id, event_type,
                                   {"action_id": action_id, "reason": reason}, correlation_id)
            self._maybe_resolve_incident(s, proposal.incident_id, correlation_id)
            return True

    def _maybe_resolve_incident(self, s: Session, incident_id: str, correlation_id: str) -> None:
        """Default policy: an incident becomes resolved only once every one of its approved actions
        has succeeded. One still executing, or failed, keeps it at "responding" for a human to see."""
        incident_row = s.get(m.IncidentRow, incident_id, with_for_update=True)
        if incident_row is None or incident_row.status != IncidentStatus.responding.value:
            return
        approved_action_ids = set(s.scalars(
            select(m.DecisionRow.action_id).join(m.ProposalRow, m.ProposalRow.action_id == m.DecisionRow.action_id)
            .where(m.ProposalRow.incident_id == incident_id, m.DecisionRow.decision == DecisionType.approved.value)))
        if not approved_action_ids:
            return
        statuses = set(s.scalars(select(m.ProposalRow.status).where(m.ProposalRow.action_id.in_(approved_action_ids))))
        if statuses == {ActionStatus.succeeded.value}:
            self._set_incident_status(s, _load(Incident, incident_row.payload), IncidentStatus.resolved, correlation_id)

    def recover_interrupted_executions(self, started_before: datetime) -> int:
        """After a restart, sandbox executions that never finished are marked failed
        ("interrupted"). Never silently retried: a side-effecting action is not re-run without a
        fresh human approval (agreement section 9)."""
        with self.session() as s:
            stuck = [(r.action_id, r.execution_id) for r in s.scalars(select(m.ExecutionRow).where(
                m.ExecutionRow.status == ActionStatus.executing.value, m.ExecutionRow.started_at < started_before))]
        return sum(1 for action_id, execution_id in stuck if self.complete_execution(
            action_id, execution_id, succeeded=False, detail="", correlation_id="corr-recovery", reason="interrupted"))

    # ---- investigations --------------------------------------------------------------
    def get_job(self, job_id: str) -> InvestigationJob:
        with self.session() as s:
            row = s.get(m.JobRow, job_id)
            if row is None:
                raise ApiError(404, ErrorCode.NOT_FOUND, "Investigation not found")
            return _load(InvestigationJob, row.payload)

    def get_incident_alerts(self, incident_id: str) -> list[AlertEvent]:
        with self.session() as s:
            row = s.get(m.IncidentRow, incident_id)
            if row is None:
                raise ApiError(404, ErrorCode.NOT_FOUND, "Incident not found")
            incident = _load(Incident, row.payload)
            stored = {r.event_id: _load(AlertEvent, r.payload) for r in s.scalars(
                select(m.AlertRow).where(m.AlertRow.event_id.in_(incident.alert_ids)))}
            return [stored[i] for i in incident.alert_ids if i in stored]

    def create_job(self, incident_id: str, key: str, mode: InvestigationMode, model_id: Optional[str],
                   requested_by: str, correlation_id: str) -> tuple[InvestigationJob, Optional[InvestigationRequest]]:
        """First transaction of an investigation: record that it was asked for, and nothing else.

        Returns (job, request). request is None when this Idempotency-Key was already used: the
        caller gets the existing job back and must not start a second run."""
        for _ in range(2):  # the same key sent twice at the same moment: the loser reads the winner's job
            try:
                with self.session() as s:
                    row = s.get(m.IncidentRow, incident_id, with_for_update=True)
                    if row is None:
                        raise ApiError(404, ErrorCode.NOT_FOUND, "Incident not found")
                    done = s.get(m.IdempotencyRow, (incident_id, key))
                    if done is not None:
                        return _load(InvestigationJob, s.get(m.JobRow, done.job_id).payload), None
                    incident = _load(Incident, row.payload)
                    if incident.status in CLOSED_STATUSES:
                        raise ApiError(409, ErrorCode.CONFLICT, "Incident is already resolved or closed")

                    now = self.now()
                    request = InvestigationRequest(
                        correlation_id=correlation_id, investigation_id=new_id("inv"),
                        incident_id=incident_id, alert_ids=incident.alert_ids, requested_at=now,
                        mode=mode, model_id=model_id or DEFAULT_MODEL_ID, requested_by=requested_by)
                    job = InvestigationJob(correlation_id=correlation_id, job_id=request.investigation_id,
                                           incident_id=incident_id, status=InvestigationStatus.queued, result=None)
                    s.add(m.JobRow(job_id=job.job_id, incident_id=incident_id, status=job.status.value,
                                   created_at=now, payload=_dump(job)))
                    s.flush()
                    s.add(m.IdempotencyRow(incident_id=incident_id, key=key, job_id=job.job_id, created_at=now))
                    self._audit(s, "investigation.requested", requested_by, job.job_id, "accepted",
                                correlation_id, {"incident_id": incident_id, "mode": mode.value})
                    self._append_event(s, incident_id, "investigation.queued",
                                       {"investigation_id": job.job_id}, correlation_id)
                    self._set_incident_status(s, incident, IncidentStatus.investigating, correlation_id,
                                              current_investigation_id=job.job_id)
                    return job, request
            except IntegrityError:
                continue
        raise ApiError(409, ErrorCode.CONFLICT, "Could not start the investigation, please try again")

    def mark_running(self, job_id: str, correlation_id: str) -> bool:
        """queued -> running. False when the job is not queued any more (for example failed by a restart)."""
        with self.session() as s:
            row = s.get(m.JobRow, job_id, with_for_update=True)
            if row is None or row.status != InvestigationStatus.queued.value:
                return False
            job = _load(InvestigationJob, row.payload).model_copy(update={"status": InvestigationStatus.running})
            row.status, row.payload = job.status.value, _dump(job)
            self._append_event(s, job.incident_id, "investigation.started", {"investigation_id": job_id}, correlation_id)
            return True

    def record_step(self, job_id: str, agent: str, message: str, correlation_id: str) -> bool:
        """An agent finished a step. Ignored (False) once the job is no longer running, for example
        after a timeout: a late runner must not keep talking."""
        with self.session() as s:
            row = s.get(m.JobRow, job_id)
            if row is None or row.status != InvestigationStatus.running.value:
                return False
            self._append_event(s, row.incident_id, "investigation.agent_step.completed",
                               {"investigation_id": job_id, "agent": agent[:200], "status": "completed",
                                "message": message[:500] or "-"}, correlation_id)
            return True

    def complete_job(self, job_id: str, outcome: RunOutcome, correlation_id: str) -> bool:
        """Last transaction: results, proposals, job and incident status and events, all or nothing.
        A result that arrives after the job was failed (timeout, restart) is thrown away.

        The runner's output is checked first (check_outcome); output that fails the checks raises
        InvalidRunnerOutput, nothing is stored, and the service marks the job failed ("runner_error").
        A result whose status is failed or cancelled fails the incident and stores no proposals: an
        investigation that did not finish must not leave actions waiting for a human to approve."""
        with self.session() as s:
            row = s.get(m.JobRow, job_id, with_for_update=True)
            if row is None or row.status != InvestigationStatus.running.value:
                return False
            incident_row = s.get(m.IncidentRow, row.incident_id, with_for_update=True)
            incident = _load(Incident, incident_row.payload)
            stored_ids = set(s.scalars(select(m.EvidenceRow.evidence_id).where(
                m.EvidenceRow.incident_id == incident.incident_id)))
            checked = check_outcome(outcome, job_id=job_id, incident_id=incident.incident_id,
                                    stored_evidence_ids=stored_ids)
            corrected = [a.action_id for a, b in zip(outcome.proposals, checked.proposals)
                         if (a.approval_required, a.status) != (b.approval_required, b.status)]
            if corrected:  # the runner asked for something it may not (no approval, or an already decided state)
                self._audit(s, "investigation.runner_output_corrected", "system", job_id, "refused",
                            correlation_id, {"action_ids": corrected})

            # needs_review (Student 2/3 agreement): the investigation still produced findings and
            # proposals, it just has no calibrated confidence yet. They are kept, exactly like a
            # completed investigation's — the Security Gate (not this method) is what blocks
            # approving them until an analyst reviews it (see review_investigation, below).
            finished = checked.result.status in (InvestigationStatus.completed, InvestigationStatus.needs_review)
            self._insert_evidence(s, incident.incident_id, checked.evidence)
            proposals = checked.proposals if finished else []
            for proposal in proposals:
                self._insert_proposal(s, proposal, investigation_id=job_id)
            job = InvestigationJob(correlation_id=correlation_id, job_id=job_id, incident_id=incident.incident_id,
                                   status=checked.result.status, result=checked.result)
            row.status, row.payload = job.status.value, _dump(job)
            if finished:
                self._append_event(s, incident.incident_id, "investigation.completed",
                                   {"investigation_id": job_id, "action_ids": [p.action_id for p in proposals]},
                                   correlation_id)
                self._set_incident_status(
                    s, incident, IncidentStatus.awaiting_approval if proposals else IncidentStatus.resolved,
                    correlation_id)
            else:
                # The reason list in the event contract is fixed, so a runner that reports failure
                # (or cancellation) shows up as runner_error; the exact status is in the job and the audit log.
                self._audit(s, "investigation.failed", "system", job_id, "refused", correlation_id,
                            {"reason": "runner_reported_" + checked.result.status.value,
                             "proposals_discarded": len(checked.proposals)})
                self._append_event(s, incident.incident_id, "investigation.failed",
                                   {"investigation_id": job_id, "reason": "runner_error"}, correlation_id)
                self._set_incident_status(s, incident, IncidentStatus.failed, correlation_id)
            return True

    def fail_job(self, job_id: str, reason: str, correlation_id: str) -> bool:
        """reason is one of: runner_error, timeout, interrupted. The incident can be investigated again."""
        with self.session() as s:
            row = s.get(m.JobRow, job_id, with_for_update=True)
            if row is None or row.status not in (InvestigationStatus.queued.value, InvestigationStatus.running.value):
                return False
            incident_row = s.get(m.IncidentRow, row.incident_id, with_for_update=True)
            incident = _load(Incident, incident_row.payload)
            job = _load(InvestigationJob, row.payload).model_copy(
                update={"status": InvestigationStatus.failed, "result": None})
            row.status, row.payload = job.status.value, _dump(job)
            self._audit(s, "investigation.failed", "system", job_id, "refused", correlation_id, {"reason": reason})
            self._append_event(s, incident.incident_id, "investigation.failed",
                               {"investigation_id": job_id, "reason": reason}, correlation_id)
            self._set_incident_status(s, incident, IncidentStatus.failed, correlation_id)
            return True

    def recover_interrupted_jobs(self, started_before: datetime) -> int:
        """After a restart, background jobs that never finished are marked failed ("interrupted")."""
        with self.session() as s:
            stuck = [(r.job_id, _load(InvestigationJob, r.payload).correlation_id) for r in s.scalars(
                select(m.JobRow).where(
                    m.JobRow.status.in_([InvestigationStatus.queued.value, InvestigationStatus.running.value]),
                    m.JobRow.created_at < started_before))]
        return sum(1 for job_id, correlation_id in stuck if self.fail_job(job_id, "interrupted", correlation_id))

    def review_investigation(self, job_id: str, reviewed_by: str, correlation_id: str,
                             note: Optional[str] = None) -> InvestigationJob:
        """An analyst clears a needs_review investigation, so the Security Gate will allow approving
        the actions it proposed. Raises ApiError: 404 if the investigation does not exist, 409 if it
        is not needs_review (nothing to review, or it already has a calibrated result) or it was
        already reviewed (review happens once; a second investigation would need its own review)."""
        with self.session() as s:
            row = s.get(m.JobRow, job_id, with_for_update=True)
            if row is None:
                raise ApiError(404, ErrorCode.NOT_FOUND, "Investigation not found")
            if row.status != InvestigationStatus.needs_review.value:
                raise ApiError(409, ErrorCode.CONFLICT, "Investigation is not awaiting review",
                               {"status": row.status})
            if row.reviewed_at is not None:
                raise ApiError(409, ErrorCode.CONFLICT, "Investigation was already reviewed",
                               {"reviewed_by": row.reviewed_by})
            now = self.now()
            row.reviewed_at, row.reviewed_by = now, reviewed_by
            job = _load(InvestigationJob, row.payload).model_copy(
                update={"reviewed_at": now, "reviewed_by": reviewed_by})
            row.payload = _dump(job)
            self._audit(s, "investigation.reviewed", reviewed_by, job_id, "accepted", correlation_id,
                        {"note": note} if note else {})
            self._append_event(s, row.incident_id, "investigation.reviewed",
                               {"investigation_id": job_id, "reviewed_by": reviewed_by}, correlation_id)
            return job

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

    def review_status(self) -> tuple[bool, Optional[str]]:
        """(blocked, investigation_id) for approving this action. blocked is True only when this
        proposal's investigation is still InvestigationStatus.needs_review and has not been
        reviewed yet (needs_review agreement). A proposal with no tracked investigation, or one
        whose investigation already completed normally or was reviewed, is never blocked."""
        assert self._row is not None
        investigation_id = self._row.investigation_id
        if investigation_id is None:
            return False, None
        job_row = self._s.get(m.JobRow, investigation_id)
        if job_row is None:
            return False, investigation_id
        blocked = job_row.status == InvestigationStatus.needs_review.value and job_row.reviewed_at is None
        return blocked, investigation_id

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
        assert self.proposal is not None
        self._store._append_event(self._s, self.proposal.incident_id, "action.decision.recorded",
                                  {"action_id": self.action_id, "decision": stored.decision.value}, correlation_id)

    def touch_incident(self, status: IncidentStatus, correlation_id: str) -> None:
        assert self.proposal is not None
        row = self._s.get(m.IncidentRow, self.proposal.incident_id, with_for_update=True)
        if row is not None:
            self._store._set_incident_status(self._s, _load(Incident, row.payload), status, correlation_id)
