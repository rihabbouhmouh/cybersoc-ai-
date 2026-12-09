"""CyberSOC AI shared contracts, schema_version "1.0".

Source of truth: the "Team Architecture and Integration Agreement" (sections 6, 7, 8).
Owner: Student 4. Any change needs a reviewed PR that also updates
contracts/jsonschema, contracts/examples and the tests (agreement section 10).

Style follows Student 3's rag/contracts.py: extra fields are forbidden,
timestamps must be timezone-aware, strings have explicit length limits.

Items marked PROPOSAL are not in the agreement text yet. They need a team decision.
"""
from enum import Enum
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    IPvAnyAddress,
    StringConstraints,
    model_validator,
)

from rag.contracts import Evidence  # Student 3 owns this model

# --------------------------------------------------------------------------- #
# Basic types
# --------------------------------------------------------------------------- #
Id = Annotated[str, StringConstraints(min_length=1, max_length=200)]
ShortText = Annotated[str, StringConstraints(min_length=1, max_length=200)]
LongText = Annotated[str, StringConstraints(min_length=1, max_length=4000)]
ProposalHash = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$")]
Confidence = Annotated[float, Field(ge=0, le=1)]


class Contract(BaseModel):
    """Base for every payload: strict, no undocumented fields."""

    model_config = ConfigDict(extra="forbid")


class Envelope(Contract):
    """Fields shared by every object (agreement section 3)."""

    schema_version: Literal["1.0"] = "1.0"
    correlation_id: Id
    trace_id: Optional[str] = None  # propagated when available


# --------------------------------------------------------------------------- #
# Enums (agreement section 8)
# --------------------------------------------------------------------------- #
class Severity(str, Enum):
    informational = "informational"
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class IncidentStatus(str, Enum):
    new = "new"
    investigating = "investigating"
    awaiting_approval = "awaiting_approval"
    responding = "responding"
    resolved = "resolved"
    closed = "closed"
    failed = "failed"


class InvestigationStatus(str, Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
    # PROPOSAL (agreed with Student 2 and Student 3, 2026-12-07): the investigation finished, but no
    # calibrated confidence score is available for its classification (no validated metadata
    # provider exists yet). The result is kept, shown as provisional, and requires analyst review
    # before any response action — see InvestigationResult.confidence and _completed_needs_findings.
    needs_review = "needs_review"
    failed = "failed"
    cancelled = "cancelled"


class ActionStatus(str, Enum):
    pending_approval = "pending_approval"
    approved = "approved"
    rejected = "rejected"
    expired = "expired"
    executing = "executing"
    succeeded = "succeeded"
    failed = "failed"


class DecisionType(str, Enum):
    approved = "approved"
    rejected = "rejected"


class AlertSource(str, Enum):
    wazuh = "wazuh"
    simulator = "simulator"


class InvestigationMode(str, Enum):
    """PROPOSAL: the agreement only shows "hybrid_rag".
    Note: retrieval modes (Student 3) are different: no_rag, vector, graph, hybrid."""

    no_rag = "no_rag"
    vector_rag = "vector_rag"
    graph_rag = "graph_rag"
    hybrid_rag = "hybrid_rag"


class ActionType(str, Enum):
    """PROPOSAL: the agreement only shows block_ip_temporarily.
    This is the allowlist enforced by the backend policy gate."""

    block_ip_temporarily = "block_ip_temporarily"
    isolate_host = "isolate_host"
    disable_account = "disable_account"
    create_ticket = "create_ticket"
    add_to_watchlist = "add_to_watchlist"


class ErrorCode(str, Enum):
    """PROPOSAL: the agreement only shows ACTION_NOT_APPROVED."""

    ACTION_NOT_APPROVED = "ACTION_NOT_APPROVED"
    ACTION_EXPIRED = "ACTION_EXPIRED"
    ACTION_HASH_MISMATCH = "ACTION_HASH_MISMATCH"
    ACTION_TYPE_NOT_ALLOWED = "ACTION_TYPE_NOT_ALLOWED"
    ACTION_ALREADY_DECIDED = "ACTION_ALREADY_DECIDED"
    # PROPOSAL (agreed with Student 2 and Student 3, 2026-12-07): an approval is refused because the
    # action's investigation is InvestigationStatus.needs_review and has not been reviewed yet (see
    # InvestigationJob.reviewed_at). Rejecting the action is still allowed; only approval is blocked.
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    RATE_LIMITED = "RATE_LIMITED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


# --------------------------------------------------------------------------- #
# 6.1 AlertEvent: Wazuh / simulator -> backend
# --------------------------------------------------------------------------- #
class AlertPayload(Contract):
    external_id: ShortText
    title: ShortText
    severity: Severity
    source_ip: Optional[IPvAnyAddress] = None  # null = unknown
    target_host_id: Optional[Id] = None
    rule_id: ShortText
    summary: Optional[Annotated[str, StringConstraints(max_length=4000)]] = None


class AlertEvent(Envelope):
    event_id: Id
    source: AlertSource
    occurred_at: AwareDatetime
    alert: AlertPayload


# --------------------------------------------------------------------------- #
# 6.2 Incident: backend -> frontend
# --------------------------------------------------------------------------- #
class Incident(Envelope):
    incident_id: Id
    created_at: AwareDatetime
    updated_at: AwareDatetime
    status: IncidentStatus
    severity: Severity
    title: ShortText
    alert_ids: list[Id] = Field(min_length=1)
    current_investigation_id: Optional[Id] = None

    @model_validator(mode="after")
    def _updated_not_before_created(self):
        if self.updated_at < self.created_at:
            raise ValueError("updated_at must not be before created_at")
        return self


# --------------------------------------------------------------------------- #
# 6.3 InvestigationRequest: backend -> LangGraph
# --------------------------------------------------------------------------- #
class InvestigationRequest(Envelope):
    investigation_id: Id
    incident_id: Id
    alert_ids: list[Id] = Field(min_length=1)
    requested_at: AwareDatetime
    mode: InvestigationMode
    model_id: Id
    requested_by: Id  # "system" or a user id


# --------------------------------------------------------------------------- #
# 6.4 Evidence: owned by Student 3. Imported, never copied, so the two sides
# cannot drift apart (a copy broke CI when "provenance" was added).
# --------------------------------------------------------------------------- #
# --------------------------------------------------------------------------- #
# 6.5 InvestigationResult: LangGraph -> backend
# --------------------------------------------------------------------------- #
class InvestigationResult(Envelope):
    investigation_id: Id
    incident_id: Id
    status: InvestigationStatus
    completed_at: Optional[AwareDatetime] = None
    classification: Optional[Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,99}$")]] = None
    severity: Optional[Severity] = None
    confidence: Optional[Confidence] = None
    summary: Optional[LongText] = None
    evidence_ids: list[Id] = Field(default_factory=list)
    model_id: Id
    action_proposal_ids: list[Id] = Field(default_factory=list)

    @model_validator(mode="after")
    def _completed_needs_findings(self):
        # PROPOSAL: findings are mandatory once the investigation has a verdict to show, whether or
        # not that verdict is backed by a calibrated confidence score.
        #   completed      -> confidence REQUIRED (a validated, calibrated score)
        #   needs_review   -> confidence FORBIDDEN (must stay null): there is no calibrated source
        #                     yet, so a number here would be a placeholder pretending otherwise. The
        #                     classification is still reported, but only as provisional, and the
        #                     backend will require human review before any response action.
        # failed / cancelled / queued / running carry no findings and are not checked here.
        if self.status in (InvestigationStatus.completed, InvestigationStatus.needs_review):
            missing = [
                name
                for name in ("completed_at", "classification", "severity", "summary")
                if getattr(self, name) is None
            ]
            if missing:
                raise ValueError(f"{self.status.value} investigation requires: " + ", ".join(missing))
            if self.status == InvestigationStatus.completed and self.confidence is None:
                raise ValueError("completed investigation requires a confidence score")
            if self.status == InvestigationStatus.needs_review and self.confidence is not None:
                raise ValueError(
                    "needs_review investigation must leave confidence null: no calibrated confidence "
                    "source is available yet, so a score must not be invented for this status")
        return self


# --------------------------------------------------------------------------- #
# 6.6 ActionProposal: agent -> backend (never execute directly)
# PROPOSAL: typed parameters per action type (no untyped nested payloads).
# --------------------------------------------------------------------------- #
class BlockIpParameters(Contract):
    ip: IPvAnyAddress
    duration_minutes: int = Field(ge=1, le=1440)


class IsolateHostParameters(Contract):
    host_id: Id


class DisableAccountParameters(Contract):
    account_id: Id


class CreateTicketParameters(Contract):
    title: ShortText
    description: LongText
    severity: Severity


class AddToWatchlistParameters(Contract):
    ip: IPvAnyAddress
    duration_days: int = Field(ge=1, le=90)


ActionParameters = Union[
    BlockIpParameters,
    IsolateHostParameters,
    DisableAccountParameters,
    CreateTicketParameters,
    AddToWatchlistParameters,
]

PARAMETER_MODELS = {
    ActionType.block_ip_temporarily: BlockIpParameters,
    ActionType.isolate_host: IsolateHostParameters,
    ActionType.disable_account: DisableAccountParameters,
    ActionType.create_ticket: CreateTicketParameters,
    ActionType.add_to_watchlist: AddToWatchlistParameters,
}


class ActionProposal(Envelope):
    action_id: Id
    incident_id: Id
    action_type: ActionType
    parameters: ActionParameters
    reason: Annotated[str, StringConstraints(min_length=1, max_length=1000)]
    evidence_ids: list[Id] = Field(min_length=1)  # PROPOSAL: no action without evidence
    risk_level: Severity
    approval_required: bool
    status: ActionStatus = ActionStatus.pending_approval
    expires_at: AwareDatetime
    # PROPOSAL: set by the backend only (agents leave it out). The UI echoes it
    # back in ActionDecision.proposal_hash. See contracts/hashing.py.
    proposal_hash: Optional[ProposalHash] = None

    @model_validator(mode="after")
    def _parameters_match_action_type(self):
        expected = PARAMETER_MODELS[self.action_type]
        if not isinstance(self.parameters, expected):
            raise ValueError(f"parameters do not match action_type {self.action_type.value}")
        return self


# --------------------------------------------------------------------------- #
# 6.7 ActionDecision: frontend -> backend
# --------------------------------------------------------------------------- #
class ActionDecision(Envelope):
    decision_id: Id
    action_id: Id
    decision: DecisionType
    approved_by: Id  # identity of the person who decided (also for rejections)
    decided_at: AwareDatetime
    proposal_hash: ProposalHash
    comment: Optional[Annotated[str, StringConstraints(max_length=1000)]] = None


# --------------------------------------------------------------------------- #
# 6.8 ActionExecutionResult: backend -> frontend
# --------------------------------------------------------------------------- #
class ActionExecutionResult(Envelope):
    execution_id: Id
    action_id: Id
    status: ActionStatus
    environment: Literal["sandbox"]  # sandbox-only execution (agreement section 9)
    started_at: AwareDatetime
    finished_at: Optional[AwareDatetime] = None
    executor: ShortText
    audit_event_id: Id
    # PROPOSAL (Step 7): one short, human-readable line describing what the sandbox simulated
    # (for example "Blocked 203.0.113.10 for 30 minute(s)"). Optional and additive: set once the
    # execution has a result (succeeded or failed), absent while it is still executing.
    detail: Optional[ShortText] = None

    @model_validator(mode="after")
    def _status_and_times(self):
        allowed = {ActionStatus.executing, ActionStatus.succeeded, ActionStatus.failed}
        if self.status not in allowed:
            raise ValueError("execution status must be executing, succeeded or failed")
        if self.status != ActionStatus.executing and self.finished_at is None:
            raise ValueError("finished_at is required once execution has ended")
        if self.finished_at is not None and self.finished_at < self.started_at:
            raise ValueError("finished_at must not be before started_at")
        return self


# --------------------------------------------------------------------------- #
# 7.1 WebSocket event envelope: server -> frontend
# PROPOSAL: payload stays a free object for now; typed payloads per event type
# are a follow-up (one model per type).
# --------------------------------------------------------------------------- #
class WsEvent(Envelope):
    event_id: Id
    type: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z_]*(\.[a-z][a-z_]*)+$")]
    occurred_at: AwareDatetime
    incident_id: Id
    sequence: int = Field(ge=1)  # PROPOSAL: increasing per incident_id
    payload: dict[str, Any]


# --------------------------------------------------------------------------- #
# 7.3 Event bus envelope (optional Kafka / Redis Streams)
# --------------------------------------------------------------------------- #
class BusEvent(Envelope):
    event_id: Id
    event_type: Annotated[str, StringConstraints(pattern=r"^soc(\.[a-z_]+)+$")]
    occurred_at: AwareDatetime
    aggregate_id: Id
    producer: ShortText
    payload: dict[str, Any]


# --------------------------------------------------------------------------- #
# 8.1 Standard error
# --------------------------------------------------------------------------- #
class ErrorBody(Contract):
    code: ErrorCode
    message: Annotated[str, StringConstraints(min_length=1, max_length=1000)]
    details: dict[str, Any] = Field(default_factory=dict)
    retryable: bool


class ErrorResponse(Envelope):
    error: ErrorBody


# --------------------------------------------------------------------------- #
# Registry used to export JSON Schema files and to drive the contract tests.
# --------------------------------------------------------------------------- #
SCHEMA_REGISTRY: dict[str, type[Contract]] = {
    "AlertEvent": AlertEvent,
    "Incident": Incident,
    "InvestigationRequest": InvestigationRequest,
    "InvestigationResult": InvestigationResult,
    "ActionProposal": ActionProposal,
    "ActionDecision": ActionDecision,
    "ActionExecutionResult": ActionExecutionResult,
    "WsEvent": WsEvent,
    "BusEvent": BusEvent,
    "ErrorResponse": ErrorResponse,
}
