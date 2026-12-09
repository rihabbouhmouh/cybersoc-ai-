
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from agents.response import response_agent
from agents.investigation_result_adapter import (
    build_investigation_result,
)
from contracts.models import InvestigationResult


def valid_state():
    state = {
        "incident_id": "inc-test-001",
        "correlation_id": "corr-test-001",
        "severity": "high",
        "evidence_ids": ["ev-test-001"],
        "investigation_summary": (
            "Synthetic SSH brute force investigation."
        ),
        "status": "investigated",
    }

    state.update(response_agent(state))
    return state


def build_result(state, **overrides):
    metadata = {
        "investigation_id": "inv-test-001",
        "model_id": "test-fixture-only",
        "classification": "suspected_brute_force",
        "confidence": 0.86,
        "completed_at": datetime.now(timezone.utc),
    }
    metadata.update(overrides)

    return build_investigation_result(
        state,
        **metadata,
    )


def test_valid_completed_investigation():
    state = valid_state()

    result = build_result(state)

    assert isinstance(result, InvestigationResult)
    assert result.status.value == "completed"
    assert result.incident_id == state["incident_id"]
    assert result.evidence_ids == ["ev-test-001"]

    assert result.action_proposal_ids == (
        state["action_proposal_ids"]
    )


@pytest.mark.parametrize(
    "missing_field",
    ["classification", "completed_at"],
)
def test_completed_rejects_missing_metadata(missing_field):
    state = valid_state()

    with pytest.raises(ValidationError):
        build_result(
            state,
            **{missing_field: None},
        )


def test_rejects_mismatched_proposal_ids():
    state = valid_state()

    state["action_proposal_ids"] = [
        "act-incorrect-id"
    ]

    with pytest.raises(
        ValueError,
        match="Action proposal IDs do not match",
    ):
        build_result(state)


def test_failed_investigation_without_actions():
    state = {
        "incident_id": "inc-failed-001",
        "correlation_id": "corr-failed-001",
        "severity": "high",
        "status": "investigation_failed",
        "evidence_ids": [],
        "investigation_summary": (
            "Retrieval failed. Analyst review required."
        ),
    }

    result = build_investigation_result(
        state,
        investigation_id="inv-failed-001",
        model_id="test-fixture-only",
    )

    assert result.status.value == "failed"
    assert result.action_proposal_ids == []


def test_failed_investigation_rejects_actions():
    state = valid_state()
    state["status"] = "investigation_failed"

    with pytest.raises(
        ValueError,
        match="Failed investigations cannot contain",
    ):
        build_result(state)


def test_rejects_unsupported_workflow_status():
    state = valid_state()
    state["status"] = "unknown_status"

    with pytest.raises(
        ValueError,
        match="Unsupported workflow status",
    ):
        build_result(state)


def test_rejects_missing_model_id():
    state = valid_state()

    with pytest.raises(ValidationError):
        build_result(state, model_id="")


def test_rejects_naive_completion_timestamp():
    state = valid_state()

    with pytest.raises(ValidationError):
        build_result(
            state,
            completed_at=datetime(2026, 11, 26, 12, 0),
        )

def test_completed_result_preserves_trace_id():
    """Completed investigations must preserve trace and correlation IDs."""

    state = valid_state()
    state["trace_id"] = "trace-completed-001"

    result = build_result(state)

    assert result.status.value == "completed"
    assert result.trace_id == "trace-completed-001"
    assert result.correlation_id == state["correlation_id"]


def test_missing_confidence_requires_human_review():
    state = valid_state()
    result = build_result(state, confidence=None)

    assert result.status.value == "needs_review"
    assert result.confidence is None
    assert result.classification == "suspected_brute_force"
    assert result.evidence_ids == ["ev-test-001"]
    assert result.action_proposal_ids == state["action_proposal_ids"]


def test_completed_still_requires_verified_confidence():
    result = build_result(valid_state())
    payload = result.model_dump(exclude={"confidence"})

    with pytest.raises(ValidationError):
        InvestigationResult.model_validate(payload)


def test_needs_review_rejects_confidence_score():
    result = build_result(valid_state(), confidence=None)
    payload = result.model_dump()
    payload["confidence"] = 0.86

    with pytest.raises(ValidationError):
        InvestigationResult.model_validate(payload)
