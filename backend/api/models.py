"""REST-only response models (the payload contracts live in contracts/models.py)."""
from typing import Annotated, Literal, Optional

from pydantic import Field, StringConstraints

from contracts.models import (
    ActionDecision,
    ActionExecutionResult,
    ActionProposal,
    AwareDatetime,
    Contract,
    Envelope,
    Evidence,
    Id,
    Incident,
    InvestigationMode,
    InvestigationResult,
    InvestigationStatus,
    ShortText,
    Severity,
    WsEvent,
)
# GraphNode/GraphEdge: Student 3 owns these models (knowledge_graph/view_contracts.py), imported
# never copied, same convention as Evidence above. They are plain pydantic (no neo4j/qdrant), so
# importing them here does not pull the graph backend's heavy dependencies into the whole API --
# only the route handler's lazy import of knowledge_graph.incident_view does that (see v1.py).
from knowledge_graph.view_contracts import GraphEdge, GraphNode


class IncidentNotification(Contract):
    incident_id: Id
    title: ShortText
    severity: Severity
    created_at: AwareDatetime
    read: bool


class NotificationInbox(Envelope):
    """The latest 30 incidents, including read items; count is scoped to these items."""
    items: list[IncidentNotification]
    unread_count: int = Field(ge=0, le=30)


class NotificationReadRequest(Contract):
    incident_ids: list[Id] = Field(min_length=1, max_length=30)


class ChatRequest(Contract):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    incident_id: Optional[Id] = None


class ChatResponse(Envelope):
    answer: str
    model_id: Id
    incident_id: Optional[Id] = None


class AlertAccepted(Envelope):
    alert_id: Id
    incident_id: Id


class IncidentPage(Envelope):
    items: list[Incident]
    next_cursor: Optional[str] = None  # opaque: pass it back as ?cursor=


AnalyticsPeriod = Literal["7d", "30d", "12mo"]


class CountItem(Contract):
    key: str
    count: int = Field(ge=0)


class ClassificationCount(Contract):
    classification: Optional[str]  # None: no current finding
    count: int = Field(ge=0)
    provisional_count: int = Field(ge=0)  # includes human-reviewed provisional classifications


class DurationMetric(Contract):
    samples: int = Field(ge=0)
    average_seconds: Optional[float] = Field(ge=0)


class AnalyticsOverview(Envelope):
    """Incident creation cohort, UTC calendar buckets; current workflow states."""
    period: AnalyticsPeriod
    from_at: AwareDatetime
    as_of: AwareDatetime
    total_incidents: int = Field(ge=0)
    active_incidents: int = Field(ge=0)
    high_critical: int = Field(ge=0)
    resolved_or_closed: int = Field(ge=0)
    awaiting_approval: int = Field(ge=0)
    review_pending: int = Field(ge=0)
    trend: list[CountItem]
    by_severity: list[CountItem]
    by_status: list[CountItem]
    by_classification: list[ClassificationCount]
    actions_by_status: list[CountItem]
    decisions: list[CountItem]
    sandbox_executions: list[CountItem]
    investigation_duration: DurationMetric
    resolution_duration: DurationMetric
    recent_incidents: list[Incident]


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
    # needs_review: set once POST /investigations/{job_id}/review clears it for approval.
    reviewed_at: Optional[AwareDatetime] = None
    reviewed_by: Optional[Id] = None


class InvestigationReview(Envelope):
    """Body of POST /investigations/{job_id}/review. No decision fields: reviewing an investigation
    is an acknowledgement, not a verdict on any one action (those are still decided individually)."""

    note: Optional[ShortText] = None


class EvidenceList(Envelope):
    incident_id: Id
    evidence: list[Evidence]


class IncidentGraph(Envelope):
    """Best-effort: the graph backend (Neo4j) only has data for the synthetic demo/test namespaces
    today (see docs/Aya_student3_handoff.md), and may not be installed or reachable at all in a
    given deployment. `available=False` means "no graph view right now" (backend not configured,
    not ready, or unreachable) -- distinct from `available=True` with empty nodes, which means the
    graph backend answered but has no data for this particular incident. Neither is an error."""

    incident_id: Id
    available: bool
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []
    truncated: bool = False


class ActionView(Envelope):
    proposal: ActionProposal
    decision: Optional[ActionDecision] = None
    execution: Optional[ActionExecutionResult] = None


# Experiment summary (agreement section 5: Student 4 builds this React page; Student 3/5 log the
# underlying runs). There is no live MLflow server wired up for this deployment, so this surfaces
# the result files the evaluation scripts already write to evaluation/results/ -- not an attempt to
# interpret or normalize their very different per-evaluator schemas, which vary file to file. The
# frontend renders .md reports as text, .json pretty-printed, .csv as a plain table, read-only.
EvaluationResultKind = Literal["json", "csv", "md", "other"]


class EvaluationResultFile(Contract):
    name: str
    kind: EvaluationResultKind
    size_bytes: int
    modified_at: AwareDatetime


class EvaluationResultsList(Envelope):
    results: list[EvaluationResultFile]


class EvaluationResultContent(Envelope):
    name: str
    kind: EvaluationResultKind
    text: str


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


class LoginRequest(Contract):
    """Not part of the five-team shared contract (contracts/), so it skips Envelope's
    schema_version/correlation_id -- the correlation id is already carried on every call via the
    X-Correlation-ID header, and a login has no incident/investigation to version against."""

    username: ShortText
    password: ShortText


class LoginResponse(Envelope):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in_seconds: int
    user_id: Id
    role: Literal["viewer", "analyst", "admin"]


class CurrentUser(Envelope):
    user_id: Id
    role: Literal["viewer", "analyst", "admin"]
