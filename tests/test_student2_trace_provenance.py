
from agents.graph import build_graph
from rag.contracts import RetrievalRequest, RetrievalResult


def test_trace_id_and_provenance_reach_rag(monkeypatch):
    """Verify trace propagation and provenance request."""

    captured_requests = []

    def fake_rag_tool(request_json):
        request = RetrievalRequest.model_validate_json(
            request_json
        )

        captured_requests.append(request)

        return RetrievalResult(
            **request.model_dump(),
            result={"evidence": []},
        ).model_dump_json()

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )

    graph = build_graph()

    result = graph.invoke(
        {
            "incident_id": "inc-trace-001",
            "correlation_id": "corr-trace-001",
            "trace_id": "trace-test-001",
            "investigation_mode": "vector_rag",
            "alert": {
                "title": "Synthetic SSH Alert",
                "severity": "high",
                "description": "Test authentication failures",
            },
        },
        config={
            "configurable": {
                "thread_id": "student2-trace-test-001"
            }
        },
    )

    assert len(captured_requests) == 1

    request = captured_requests[0]

    assert request.trace_id == "trace-test-001"
    assert request.correlation_id == "corr-trace-001"
    assert request.include_provenance is True
    assert request.mode == "vector"

    assert result["trace_id"] == "trace-test-001"
    assert result["correlation_id"] == "corr-trace-001"

    # Empty retrieval must not produce actions.
    assert result["evidence_ids"] == []
    assert result["action_proposal_ids"] == []
    assert result["recommended_actions"] == []
    assert result["requires_human_review"] is True
    assert result["status"] == "response_review_required"

def test_trace_id_reaches_threat_intelligence(monkeypatch):
    """Verify that trace IDs reach the TI request."""

    import pytest

    from agents.investigation import investigation_agent
    from rag.contracts import RetrievalRequest, RetrievalResult
    from threat_intel.contracts import EnrichmentRequest

    captured_requests = []

    def fake_rag_tool(request_json):
        request = RetrievalRequest.model_validate_json(request_json)

        return RetrievalResult(
            **request.model_dump(),
            result={"evidence": []},
        ).model_dump_json()

    def fake_ti_tool(request_json):
        request = EnrichmentRequest.model_validate_json(request_json)
        captured_requests.append(request)

        # Stop here: this test checks request propagation only.
        raise RuntimeError("TI request captured")

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )

    monkeypatch.setattr(
        "agents.investigation.threat_intelligence_tool",
        fake_ti_tool,
    )

    state = {
        "incident_id": "inc-ti-001",
        "correlation_id": "corr-ti-001",
        "trace_id": "trace-ti-001",
        "severity": "high",
        "investigation_mode": "vector_rag",
        "cve_id": "CVE-2024-12345",
        "alert": {
            "title": "Synthetic CVE Alert",
            "severity": "high",
            "description": "Test incident",
        },
    }

    with pytest.raises(RuntimeError, match="TI request captured"):
        investigation_agent(state)

    assert len(captured_requests) == 1
    assert captured_requests[0].trace_id == "trace-ti-001"
    assert captured_requests[0].correlation_id == "corr-ti-001"
    assert captured_requests[0].incident_id == "inc-ti-001"
