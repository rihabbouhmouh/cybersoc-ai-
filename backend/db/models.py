"""Tables. Each contract object is stored as a JSON document (payload) so it comes back
exactly as validated, plus a few real columns for filtering, constraints and triggers.

Database-level guarantees (see migrations/versions/0001_initial_schema.py):
  * audit_events and action_decisions are append-only (triggers refuse UPDATE and DELETE)
  * the fields covered by the approval hash cannot change after a proposal is stored
  * one decision per action (unique), and a decision must carry the stored proposal's hash
    (composite foreign key)
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, ForeignKey, ForeignKeyConstraint, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, JsonDoc, UTCDateTime

Id = String(200)


class IncidentRow(Base):
    __tablename__ = "incidents"
    incident_id: Mapped[str] = mapped_column(Id, primary_key=True)
    status: Mapped[str] = mapped_column(String(32), index=True)
    severity: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime)
    current_investigation_id: Mapped[Optional[str]] = mapped_column(Id)
    payload: Mapped[dict] = mapped_column(JsonDoc)


class AlertRow(Base):
    __tablename__ = "alerts"
    alert_id: Mapped[str] = mapped_column(Id, primary_key=True)
    event_id: Mapped[str] = mapped_column(Id, unique=True)
    source: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(Id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.incident_id"), index=True)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime)
    payload: Mapped[dict] = mapped_column(JsonDoc)
    __table_args__ = (UniqueConstraint("source", "external_id"),)


class JobRow(Base):
    __tablename__ = "investigation_jobs"
    job_id: Mapped[str] = mapped_column(Id, primary_key=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.incident_id"), index=True)
    status: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)
    payload: Mapped[dict] = mapped_column(JsonDoc)
    # needs_review (Student 2/3 agreement, 2026-12-07): set once an analyst clears a needs_review
    # investigation, so its proposed actions become approvable again (see the Security Gate).
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
    reviewed_by: Mapped[Optional[str]] = mapped_column(Id)


class IdempotencyRow(Base):
    __tablename__ = "idempotency_keys"
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.incident_id"), primary_key=True)
    key: Mapped[str] = mapped_column(Id, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("investigation_jobs.job_id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class EvidenceRow(Base):
    __tablename__ = "evidence"
    row_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    evidence_id: Mapped[str] = mapped_column(Id)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.incident_id"), index=True)
    retrieved_at: Mapped[datetime] = mapped_column(UTCDateTime)
    payload: Mapped[dict] = mapped_column(JsonDoc)
    # The same source passage has the same id in every incident, but only once inside one incident.
    __table_args__ = (UniqueConstraint("incident_id", "evidence_id"),)


class ProposalRow(Base):
    __tablename__ = "action_proposals"
    action_id: Mapped[str] = mapped_column(Id, primary_key=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.incident_id"), index=True)
    action_type: Mapped[str] = mapped_column(String(64))
    parameters: Mapped[dict] = mapped_column(JsonDoc)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    proposal_hash: Mapped[str] = mapped_column(String(71))  # "sha256:" + 64 hex
    status: Mapped[str] = mapped_column(String(32), index=True)
    payload: Mapped[dict] = mapped_column(JsonDoc)
    # needs_review: which investigation proposed this action, so the Security Gate can tell whether
    # it is still waiting on a human review (see JobRow.reviewed_at). Nullable: not every proposal
    # was created by a tracked investigation (tests insert some directly), and old rows predate this.
    investigation_id: Mapped[Optional[str]] = mapped_column(ForeignKey("investigation_jobs.job_id"), index=True)
    # Target of the composite foreign key from action_decisions.
    __table_args__ = (UniqueConstraint("action_id", "proposal_hash"),)


class DecisionRow(Base):
    __tablename__ = "action_decisions"
    decision_id: Mapped[str] = mapped_column(Id, primary_key=True)
    action_id: Mapped[str] = mapped_column(Id, unique=True)  # one decision per action
    proposal_hash: Mapped[str] = mapped_column(String(71))
    decision: Mapped[str] = mapped_column(String(16))
    approved_by: Mapped[str] = mapped_column(Id)
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime)
    received_payload: Mapped[dict] = mapped_column(JsonDoc)  # exactly what the client sent
    stored_payload: Mapped[dict] = mapped_column(JsonDoc)  # with the server's decision time
    __table_args__ = (
        ForeignKeyConstraint(
            ["action_id", "proposal_hash"],
            ["action_proposals.action_id", "action_proposals.proposal_hash"],
        ),
    )


class ExecutionRow(Base):
    """Filled by the sandbox executor (Step 7)."""

    __tablename__ = "action_executions"
    execution_id: Mapped[str] = mapped_column(Id, primary_key=True)
    action_id: Mapped[str] = mapped_column(ForeignKey("action_proposals.action_id"), unique=True)
    status: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    payload: Mapped[dict] = mapped_column(JsonDoc)


class AuditRow(Base):
    __tablename__ = "audit_events"
    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_event_id: Mapped[str] = mapped_column(Id, unique=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    actor: Mapped[str] = mapped_column(Id)
    subject_id: Mapped[str] = mapped_column(Id, index=True)
    outcome: Mapped[str] = mapped_column(String(16))
    correlation_id: Mapped[str] = mapped_column(Id)
    at: Mapped[datetime] = mapped_column(UTCDateTime)
    details: Mapped[dict] = mapped_column(JsonDoc)


class EventRow(Base):
    """Live events, kept so a client that reconnects can catch up (append-only, like the audit log).
    `sequence` counts up per incident, starting at 1."""

    __tablename__ = "incident_events"
    event_id: Mapped[str] = mapped_column(Id, primary_key=True)
    incident_id: Mapped[str] = mapped_column(ForeignKey("incidents.incident_id"), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(64))
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)
    correlation_id: Mapped[str] = mapped_column(Id)
    payload: Mapped[dict] = mapped_column(JsonDoc)
    __table_args__ = (UniqueConstraint("incident_id", "sequence"),)


class UserRow(Base):
    """Real accounts (Step 8). The JWT only carries user_id (the `sub` claim); role is always
    re-read from here on every request, so a role change (or deactivation) takes effect on the
    very next call -- it never waits for the token to expire or for the user to log in again."""

    __tablename__ = "users"
    user_id: Mapped[str] = mapped_column(Id, primary_key=True)
    # unique=True only (no separate index=True): matches the AlertRow.event_id pattern above --
    # one UniqueConstraint, not a UniqueConstraint plus a redundant separate index.
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))  # bcrypt, includes its own salt
    role: Mapped[str] = mapped_column(String(16))
    is_active: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class NotificationReadRow(Base):
    """A personal acknowledgement, never an incident or workflow transition."""

    __tablename__ = "incident_notification_reads"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        ForeignKey("incidents.incident_id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(UTCDateTime)


class TicketRow(Base):
    """One-use WebSocket tickets. Only the SHA-256 of the ticket is stored, never the ticket itself."""

    __tablename__ = "ws_tickets"
    ticket_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(Id)
    role: Mapped[str] = mapped_column(String(16))
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    used_at: Mapped[Optional[datetime]] = mapped_column(UTCDateTime)
