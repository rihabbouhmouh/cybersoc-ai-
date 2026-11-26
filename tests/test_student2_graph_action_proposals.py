
from datetime import datetime, timezone

import pytest

from agents.graph import build_graph
from contracts.models import ActionProposal
from rag.contracts import RetrievalRequest, RetrievalResult


@pytest.mark.parametrize("has_evidence", [True, False])
def test_graph_action_proposal_integration(monkeypatch, has_evidence):
    """Test Triage -> Investigation -> Response with mocked RAG."""

    def fake_rag_tool(request_json):
        request = RetrievalRequest.model_validate_json(request_json)

        assert request.mode == "vector"

        evidence = []

        if has_evidence:
            evidence = [
                {
                    "evidence_id": "ev-e2e-001",
                    "source_type": "test_fixture",
                    "source_ref": "fixture-ssh-001",
                    "text_excerpt": (
                        "Synthetic SSH authentication failures "
                        "used only for integration testing."
                    ),
                    "score": 0.95,
                    "retrieved_at": datetime.now(timezone.utc),
                }
            ]

        return RetrievalResult(
            **request.model_dump(),
            result={"evidence": evidence},
        ).model_dump_json()

    # Mock the RAG boundary without changing Student 3 files.
    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )

    graph = build_graph()

    result = graph.invoke(
        {
            "incident_id": "inc-e2e-001",
            "correlation_id": "corr-e2e-001",
            "investigation_mode": "vector_rag",
            "alert": {
                "title": "SSH Brute Force",
                "severity": "high",
            },
        },
        config={
            "configurable": {
                "thread_id": f"student2-e2e-{has_evidence}"
            }
        },
    )

    assert result["severity"] == "high"
    assert "investigation_summary" in result

    if has_evidence:
        # Successful investigation with supporting evidence.
        assert result["evidence_ids"] == ["ev-e2e-001"]
        assert result["status"] == "response_proposed"

        assert len(result["recommended_actions"]) == 1
        assert len(result["action_proposal_ids"]) == 1

        action_data = result["recommended_actions"][0]

        # Validate the official Student 4 contract.
        proposal = ActionProposal.model_validate(action_data)

        assert proposal.action_type.value == "create_ticket"
        assert proposal.evidence_ids == ["ev-e2e-001"]
        assert proposal.approval_required is True
        assert proposal.status.value == "pending_approval"

        assert result["action_proposal_ids"] == [
            proposal.action_id
        ]

        # The backend owns the proposal hash.
        assert "proposal_hash" not in action_data

    else:
        # Retrieval succeeded but supplied no evidence.
        assert result["evidence_ids"] == []
        assert result["recommended_actions"] == []
        assert result["action_proposal_ids"] == []
        assert result["requires_human_review"] is True
        assert result["status"] == "response_review_required"
