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
