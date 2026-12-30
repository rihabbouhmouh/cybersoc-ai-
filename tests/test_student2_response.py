
from datetime import datetime, timezone

import pytest

from agents.response import response_agent
from contracts.models import ActionProposal


def valid_state(severity="high"):
    return {
        "severity": severity,
        "incident_id": "inc-001",
        "correlation_id": "corr-001",
        "evidence_ids": ["ev-001", "ev-002"],
        "investigation_summary": "Suspicious authentication activity detected.",
    }


@pytest.mark.parametrize("severity", ["medium", "high", "critical"])
def test_response_creates_valid_proposal(severity):
    state = valid_state(severity)

    result = response_agent(state)

    assert result["status"] == "response_proposed"
    assert len(result["recommended_actions"]) == 1

    action_data = result["recommended_actions"][0]

    # Validate against Student 4's official contract.
    proposal = ActionProposal.model_validate(action_data)

    assert proposal.action_type.value == "create_ticket"
    assert proposal.incident_id == "inc-001"
    assert proposal.correlation_id == "corr-001"
    assert proposal.risk_level.value == severity
    assert proposal.parameters.severity.value == severity

    assert proposal.evidence_ids == ["ev-001", "ev-002"]
    assert proposal.approval_required is True
    assert proposal.status.value == "pending_approval"

    # The backend, not Student 2, generates proposal_hash.
    assert "proposal_hash" not in action_data

    # The expiration must be timezone-aware and in the future.
    assert proposal.expires_at.utcoffset() is not None
    assert proposal.expires_at > datetime.now(timezone.utc)


@pytest.mark.parametrize("severity", ["informational", "low"])
def test_response_low_severity_no_action(severity):
    result = response_agent(valid_state(severity))

    assert result["status"] == "response_proposed"
    assert result["recommended_actions"] == []


@pytest.mark.parametrize("evidence_ids", [[], None, [""]])
def test_response_without_valid_evidence(evidence_ids):
    state = valid_state()
    state["evidence_ids"] = evidence_ids

    result = response_agent(state)

    assert result["recommended_actions"] == []
    assert result["requires_human_review"] is True
    assert result["status"] == "response_review_required"


@pytest.mark.parametrize(
    "field",
    ["incident_id", "correlation_id"],
)
def test_response_missing_required_ids(field):
    state = valid_state()
    state.pop(field)

    result = response_agent(state)

    assert result["recommended_actions"] == []
    assert result["requires_human_review"] is True
    assert result["status"] == "response_review_required"


@pytest.mark.parametrize(
    "evidence_ids",
    [
        ["ev-001", ""],
        [123],
        "ev-001",
    ],
)
def test_response_rejects_invalid_evidence_ids(evidence_ids):
    state = valid_state()
    state["evidence_ids"] = evidence_ids

    result = response_agent(state)

    assert result["recommended_actions"] == []
    assert result["requires_human_review"] is True
    assert result["status"] == "response_review_required"


def test_response_does_not_modify_original_evidence():
    evidence = ["ev-001"]
    state = valid_state()
    state["evidence_ids"] = evidence

    result = response_agent(state)

    action = result["recommended_actions"][0]
    action["evidence_ids"].append("ev-002")

    assert evidence == ["ev-001"]
    assert state["evidence_ids"] == ["ev-001"]


def test_response_generates_unique_action_ids():
    state = valid_state()

    first_result = response_agent(state)
    second_result = response_agent(state)

    first_id = first_result["recommended_actions"][0]["action_id"]
    second_id = second_result["recommended_actions"][0]["action_id"]

    assert first_id
    assert second_id
    assert first_id != second_id


def test_response_includes_investigation_summary():
    state = valid_state()
    result = response_agent(state)

    action = result["recommended_actions"][0]

    assert (
        action["parameters"]["description"]
        == "Suspicious authentication activity detected."
    )
