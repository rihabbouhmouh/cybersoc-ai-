"""Contract tests for live events: every event type has a typed payload, and bad ones are refused."""
import json
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from contracts.events import EVENT_PAYLOADS, WsClientMessage, WsControl, validate_payload  # noqa: E402
from contracts.models import WsEvent  # noqa: E402

VALID = {
    "investigation.queued": {"investigation_id": "inv-1"},
    "investigation.started": {"investigation_id": "inv-1"},
    "investigation.agent_step.completed": {"investigation_id": "inv-1", "agent": "triage", "status": "completed",
                                           "message": "Severity classified as high"},
    "investigation.completed": {"investigation_id": "inv-1", "action_ids": ["act-1", "act-2"]},
    "investigation.failed": {"investigation_id": "inv-1", "reason": "timeout"},
    "incident.status_changed": {"status": "awaiting_approval"},
    "action.decision.recorded": {"action_id": "act-1", "decision": "approved"},
    "action.execution.started": {"action_id": "act-1", "action_type": "block_ip_temporarily"},
    "action.execution.succeeded": {"action_id": "act-1", "detail": "[sandbox] Blocked 203.0.113.10 for 30 minute(s)"},
    "action.execution.failed": {"action_id": "act-1", "reason": "adapter_error"},
    "investigation.reviewed": {"investigation_id": "inv-1", "reviewed_by": "analyst-01"},
}


def test_every_event_type_has_a_valid_example():
    assert set(VALID) == set(EVENT_PAYLOADS)


@pytest.mark.parametrize("event_type", sorted(VALID))
def test_valid_payloads_are_accepted(event_type):
    assert validate_payload(event_type, VALID[event_type]) == VALID[event_type]


@pytest.mark.parametrize("event_type,payload", [
    ("investigation.queued", {}),
    ("investigation.queued", {"investigation_id": ""}),
    ("investigation.queued", {"investigation_id": "inv-1", "extra": "x"}),
    ("investigation.agent_step.completed", {"investigation_id": "inv-1", "agent": "triage", "status": "running", "message": "x"}),
    ("investigation.agent_step.completed", {"investigation_id": "inv-1", "agent": "triage", "status": "completed", "message": ""}),
    ("investigation.agent_step.completed", {"investigation_id": "inv-1", "agent": "triage", "status": "completed", "message": "x" * 501}),
    ("investigation.completed", {"investigation_id": "inv-1"}),
    ("investigation.failed", {"investigation_id": "inv-1", "reason": "Traceback (most recent call last): secret"}),
    ("incident.status_changed", {"status": "open"}),
    ("action.decision.recorded", {"action_id": "act-1", "decision": "maybe"}),
    ("action.execution.started", {"action_id": "act-1"}),
    ("action.execution.succeeded", {"action_id": "act-1", "detail": ""}),
    ("action.execution.failed", {"action_id": "act-1", "reason": "Traceback (most recent call last): secret"}),
    ("investigation.reviewed", {"investigation_id": "inv-1"}),
    ("investigation.reviewed", {"investigation_id": "inv-1", "reviewed_by": ""}),
    ("investigation.reviewed", {"investigation_id": "inv-1", "reviewed_by": "analyst-01", "extra": "x"}),
])
def test_invalid_payloads_are_refused(event_type, payload):
    with pytest.raises(ValidationError):
        validate_payload(event_type, payload)


def test_unknown_event_type_is_refused():
    with pytest.raises(ValueError, match="unknown event type"):
        validate_payload("investigation.exploded", {})


def test_the_agreement_example_event_is_consistent_with_its_payload_type():
    event = json.loads((ROOT / "contracts" / "examples" / "ws_event.json").read_text(encoding="utf-8"))
    WsEvent.model_validate(event)
    assert validate_payload(event["type"], event["payload"]) == event["payload"]


def test_a_negative_last_sequence_is_refused():
    with pytest.raises(ValidationError):
        WsClientMessage(action="subscribe", incident_id="inc-1", last_sequence=-1)


def test_control_messages_cannot_carry_unknown_fields():
    with pytest.raises(ValidationError):
        WsControl.model_validate({"kind": "subscribed", "incident_id": "inc-1", "debug": "x"})
