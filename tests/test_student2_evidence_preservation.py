
import json
from datetime import datetime, timezone

import pytest

from agents.graph import build_graph
from rag.contracts import Evidence, RetrievalRequest, RetrievalResult


@pytest.mark.parametrize("has_evidence", [True, False])
def test_graph_preserves_retrieved_evidence(
    monkeypatch, has_evidence
):
    """Ensure validated RAG evidence reaches the final state."""

    def fake_rag_tool(request_json):
        request = RetrievalRequest.model_validate_json(
            request_json
        )

        assert request.mode == "vector"

        evidence = []

        if has_evidence:
            evidence = [
                {
                    "evidence_id": "ev-test-001",
                    "source_type": "test_fixture",
                    "source_ref": "fixture-001",
                    "text_excerpt": (
                        "Synthetic SSH failures for testing."
                    ),
                    "score": 0.95,
                    "retrieved_at": datetime.now(timezone.utc),
                }
            ]

        return RetrievalResult(
            **request.model_dump(),
            result={"evidence": evidence},
        ).model_dump_json()

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )

    graph = build_graph()

    result = graph.invoke(
        {
            "incident_id": "inc-evidence-test",
            "correlation_id": "corr-evidence-test",
            "investigation_mode": "vector_rag",
            "alert": {
                "title": "SSH Brute Force",
                "severity": "high",
            },
        },
        config={
            "configurable": {
                "thread_id": f"evidence-test-{has_evidence}"
            }
        },
    )

    if has_evidence:
        assert result["evidence_ids"] == [
            "ev-test-001"
        ]

        assert len(result["retrieved_evidence"]) == 1

        evidence_data = result["retrieved_evidence"][0]

        # Validate the preserved evidence using Student 3's contract.
        evidence = Evidence.model_validate_json(
            json.dumps(evidence_data)
        )

        assert evidence.evidence_id == "ev-test-001"
        assert evidence.source_type == "test_fixture"
        assert evidence.score == 0.95
        assert evidence.retrieved_at.utcoffset().total_seconds() == 0

        assert result["status"] == "response_proposed"

    else:
        assert result["evidence_ids"] == []
        assert result["retrieved_evidence"] == []
        assert result["recommended_actions"] == []
        assert result["action_proposal_ids"] == []
        assert result["requires_human_review"] is True
        assert result["status"] == "response_review_required"
