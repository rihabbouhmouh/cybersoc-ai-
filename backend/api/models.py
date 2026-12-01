"""REST-only response models (the payload contracts live in contracts/models.py)."""
from typing import Literal, Optional

from contracts.models import (
    ActionDecision,
    ActionExecutionResult,
    ActionProposal,
    Contract,
    Envelope,
    Evidence,
    Id,
    Incident,
    InvestigationMode,
    InvestigationResult,
    InvestigationStatus,
    WsEvent,
)


class AlertAccepted(Envelope):
    alert_id: Id
    incident_id: Id


class IncidentPage(Envelope):
    items: list[Incident]
    next_cursor: Optional[str] = None  # opaque: pass it back as ?cursor=


class InvestigationStart(Contract):
    mode: InvestigationMode = InvestigationMode.hybrid_rag
    model_id: Optional[Id] = None  # backend default when omitted


class JobAccepted(Envelope):
    job_id: Id
    incident_id: Id
    status: InvestigationStatus


class InvestigationJob(Envelope):
    job_id: Id
    incident_id: Id
    status: InvestigationStatus
    result: Optional[InvestigationResult] = None


class EvidenceList(Envelope):
    incident_id: Id
    evidence: list[Evidence]


class ActionView(Envelope):
    proposal: ActionProposal
    decision: Optional[ActionDecision] = None
    execution: Optional[ActionExecutionResult] = None


class HealthResponse(Envelope):
    status: Literal["ok", "degraded"]
    version: str
    checks: dict[str, str]


class WsTicket(Envelope):
    ticket: str  # one-use, valid for a few seconds: put it in the WebSocket address, then discard it
    expires_in_seconds: int


class EventPage(Envelope):
    incident_id: Id
    items: list[WsEvent]
    last_sequence: int  # pass it back as ?after_sequence= to get the next events


class ActionList(Envelope):
    incident_id: Id
    items: list[ActionView]  # all proposals of the incident, from every investigation
