
from agents.response import response_agent
from contracts.models import ActionProposal


def valid_state():
    return {
        "severity": "high",
        "incident_id": "inc-001",
        "correlation_id": "corr-001",
        "evidence_ids": ["ev-001"],
        "investigation_summary": "Suspicious SSH activity detected.",
    }


def test_action_proposal_ids_match():
    result = response_agent(valid_state())

    assert result["status"] == "response_proposed"
    assert len(result["recommended_actions"]) == 1
    assert len(result["action_proposal_ids"]) == 1

    action = result["recommended_actions"][0]

    # Both IDs must refer to the same validated proposal.
    proposal = ActionProposal.model_validate(action)

    assert result["action_proposal_ids"] == [proposal.action_id]
    assert proposal.approval_required is True
    assert "proposal_hash" not in action


def test_no_evidence_no_proposal_ids():
    state = valid_state()
    state["evidence_ids"] = []

    result = response_agent(state)

    assert result["recommended_actions"] == []
    assert result["action_proposal_ids"] == []
    assert result["requires_human_review"] is True
    assert result["status"] == "response_review_required"


def test_missing_correlation_id_no_proposal_ids():
    state = valid_state()
    state.pop("correlation_id")

    result = response_agent(state)

    assert result["recommended_actions"] == []
    assert result["action_proposal_ids"] == []
    assert result["requires_human_review"] is True


def test_contract_validation_failure_no_proposal_ids():
    state = valid_state()

    # The official contract limits IDs to 200 characters.
    state["incident_id"] = "x" * 201

    result = response_agent(state)

    assert result["recommended_actions"] == []
    assert result["action_proposal_ids"] == []
    assert result["requires_human_review"] is True
    assert "ACTION_PROPOSAL_VALIDATION_FAILED" in result["errors"]


def test_low_severity_no_proposal_ids():
    state = valid_state()
    state["severity"] = "low"

    result = response_agent(state)

    assert result["recommended_actions"] == []
    assert result["action_proposal_ids"] == []
    assert result["status"] == "response_proposed"
