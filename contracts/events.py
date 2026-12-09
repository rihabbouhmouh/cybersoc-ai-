"""Live events and WebSocket messages (agreement section 7).

Events are notifications, never the source of truth: a client that misses one reconnects with
last_sequence and calls the REST routes to reconcile. Each event type has a typed payload.
The server refuses to emit an event whose payload does not match its type.
"""
from typing import Annotated, Literal, Optional

from pydantic import Field, StringConstraints

from .models import Contract, DecisionType, ErrorCode, Id, IncidentStatus, ShortText

Message = Annotated[str, StringConstraints(min_length=1, max_length=500)]


class InvestigationRefPayload(Contract):
    """investigation.queued, investigation.started"""

    investigation_id: Id


class AgentStepPayload(Contract):
    """investigation.agent_step.completed: one agent finished one step."""

    investigation_id: Id
    agent: ShortText
    status: Literal["completed", "failed"]
    message: Message


class InvestigationCompletedPayload(Contract):
    investigation_id: Id
    action_ids: list[Id]  # proposals waiting for a human decision


class InvestigationFailedPayload(Contract):
    investigation_id: Id
    # A fixed list on purpose: error texts from agents or models never reach the browser.
    reason: Literal["runner_error", "timeout", "interrupted"]


class IncidentStatusPayload(Contract):
    status: IncidentStatus


class DecisionRecordedPayload(Contract):
    action_id: Id
    decision: DecisionType


class ActionExecutionStartedPayload(Contract):
    """action.execution.started: the sandbox has claimed this approved action and begun
    simulating it (agreement section 9 — never a real device, firewall or account)."""

    action_id: Id
    action_type: ShortText


class ActionExecutionSucceededPayload(Contract):
    action_id: Id
    detail: Message  # the one line the sandbox adapter reports, e.g. "Blocked 203.0.113.10 for 30 minute(s)"


class ActionExecutionFailedPayload(Contract):
    action_id: Id
    # A fixed list on purpose, like investigation.failed: no adapter exception text reaches the browser.
    reason: Literal["adapter_error", "timeout", "interrupted"]


class InvestigationReviewedPayload(Contract):
    """An analyst cleared a needs_review investigation; the Security Gate will now allow approving
    its proposed actions."""

    investigation_id: Id
    reviewed_by: Id


EVENT_PAYLOADS: dict[str, type[Contract]] = {
    "investigation.queued": InvestigationRefPayload,
    "investigation.started": InvestigationRefPayload,
    "investigation.agent_step.completed": AgentStepPayload,
    "investigation.completed": InvestigationCompletedPayload,
    "investigation.failed": InvestigationFailedPayload,
    "incident.status_changed": IncidentStatusPayload,
    "action.decision.recorded": DecisionRecordedPayload,
    "action.execution.started": ActionExecutionStartedPayload,
    "action.execution.succeeded": ActionExecutionSucceededPayload,
    "action.execution.failed": ActionExecutionFailedPayload,
    "investigation.reviewed": InvestigationReviewedPayload,
}


def validate_payload(event_type: str, payload: dict) -> dict:
    """Returns the payload in its canonical JSON form, or raises ValueError."""
    model = EVENT_PAYLOADS.get(event_type)
    if model is None:
        raise ValueError(f"unknown event type: {event_type}")
    return model.model_validate(payload).model_dump(mode="json")


# --------------------------------------------------------------------------- #
# Messages that are not events
# --------------------------------------------------------------------------- #
class WsClientMessage(Contract):
    """Client to server, after connecting with a ticket: choose which incident to follow."""

    schema_version: Literal["1.0"] = "1.0"
    action: Literal["subscribe", "unsubscribe"]
    incident_id: Id
    last_sequence: int = Field(default=0, ge=0)  # subscribe: replay events after this sequence (0 = from the start)


class WsControl(Contract):
    """Server to client: answers to a subscription. Events themselves are WsEvent objects."""

    schema_version: Literal["1.0"] = "1.0"
    kind: Literal["subscribed", "unsubscribed", "error"]
    incident_id: Optional[Id] = None
    code: Optional[ErrorCode] = None
    message: Optional[Message] = None


EVENT_SCHEMAS: dict[str, type[Contract]] = {
    "InvestigationRefPayload": InvestigationRefPayload,
    "AgentStepPayload": AgentStepPayload,
    "InvestigationCompletedPayload": InvestigationCompletedPayload,
    "InvestigationFailedPayload": InvestigationFailedPayload,
    "IncidentStatusPayload": IncidentStatusPayload,
    "DecisionRecordedPayload": DecisionRecordedPayload,
    "ActionExecutionStartedPayload": ActionExecutionStartedPayload,
    "ActionExecutionSucceededPayload": ActionExecutionSucceededPayload,
    "ActionExecutionFailedPayload": ActionExecutionFailedPayload,
    "InvestigationReviewedPayload": InvestigationReviewedPayload,
    "WsClientMessage": WsClientMessage,
    "WsControl": WsControl,
}
