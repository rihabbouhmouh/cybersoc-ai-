
from agents.graph import build_graph


def test_high_severity_workflow():
    graph = build_graph()

    result = graph.invoke({
        "incident_id": "INC-001",
        "alert": {"severity": "high"}
    }, config={"configurable": {"thread_id": "INC-001"}})

    assert result["severity"] == "high"
    assert result["status"] == "response_proposed"
    assert "investigation_summary" in result
    assert len(result["recommended_actions"]) > 0


def test_low_severity_workflow():
    graph = build_graph()

    result = graph.invoke({
        "incident_id": "INC-002",
        "alert": {"severity": "low"}
    }, config={"configurable": {"thread_id": "INC-002"}})

    assert result["severity"] == "low"
    assert result["status"] == "triaged"
    assert "investigation_summary" not in result
    assert "recommended_actions" not in result

def test_retrieval_failure_stops_response(monkeypatch):
    from rag.tool_contracts import (
        ToolError,
        ToolErrorBody,
        ToolErrorDetails,
    )

    def fake_rag_tool(request_json):
        from rag.contracts import RetrievalRequest

        request = RetrievalRequest.model_validate_json(
            request_json
        )

        error = ToolError(
            correlation_id=request.correlation_id,
            trace_id=request.trace_id,
            error=ToolErrorBody(
                code="RETRIEVAL_TIMEOUT",
                message="Retrieval deadline exceeded",
                retryable=True,
                details=ToolErrorDetails(
                    request_id=request.request_id,
                    incident_id=request.incident_id,
                ),
            ),
        )

        return error.model_dump_json()

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool
    )

    graph = build_graph()

    result = graph.invoke({
        "incident_id": "INC-003",
        "correlation_id": "corr-003",
        "alert": {
            "title": "SSH Brute Force",
            "severity": "high",
        },
    }, config={"configurable": {"thread_id": "INC-003"}})

    assert result["status"] == "investigation_failed"
    assert "RETRIEVAL_TIMEOUT" in result["errors"]
    assert "recommended_actions" not in result


def test_retrieval_retry_succeeds(monkeypatch):
    from rag.contracts import RetrievalRequest, RetrievalResult
    from rag.tool_contracts import (
        ToolError, ToolErrorBody, ToolErrorDetails
    )

    calls = []

    def fake_rag_tool(request_json):
        request = RetrievalRequest.model_validate_json(request_json)
        calls.append(request.request_id)

        if len(calls) == 1:
            return ToolError(
                correlation_id=request.correlation_id,
                error=ToolErrorBody(
                    code="RETRIEVAL_TIMEOUT",
                    message="Temporary timeout",
                    retryable=True,
                    details=ToolErrorDetails(
                        request_id=request.request_id,
                        incident_id=request.incident_id,
                    ),
                ),
            ).model_dump_json()

        return RetrievalResult(
            **request.model_dump(),
            result={"evidence": []},
        ).model_dump_json()

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )

    graph = build_graph()
    result = graph.invoke({
        "incident_id": "INC-004",
        "alert": {
            "title": "SSH Brute Force",
            "severity": "high",
        },
    }, config={"configurable": {"thread_id": "INC-004"}})

    assert len(calls) == 2
    assert result["status"] == "response_proposed"
    assert result["evidence_ids"] == []


def test_human_escalation_after_retry_failure(monkeypatch):
    from rag.contracts import RetrievalRequest
    from rag.tool_contracts import (
        ToolError,
        ToolErrorBody,
        ToolErrorDetails,
    )

    calls = []

    def fake_rag_tool(request_json):
        request = RetrievalRequest.model_validate_json(request_json)
        calls.append(request.request_id)

        return ToolError(
            correlation_id=request.correlation_id,
            error=ToolErrorBody(
                code="RETRIEVAL_TIMEOUT",
                message="Retrieval deadline exceeded",
                retryable=True,
                details=ToolErrorDetails(
                    request_id=request.request_id,
                    incident_id=request.incident_id,
                ),
            ),
        ).model_dump_json()

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )

    graph = build_graph()

    result = graph.invoke({
        "incident_id": "INC-005",
        "alert": {
            "title": "SSH Brute Force",
            "severity": "high",
        },
    }, config={"configurable": {"thread_id": "INC-005"}})

    assert len(calls) == 2
    assert result["retry_count"] == 1
    assert result["requires_human_review"] is True
    assert "RETRIEVAL_TIMEOUT" in result["escalation_reason"]
    assert result["status"] == "investigation_failed"
    assert "recommended_actions" not in result


def test_non_retryable_error_escalates_immediately(monkeypatch):
    from rag.contracts import RetrievalRequest
    from rag.tool_contracts import (
        ToolError,
        ToolErrorBody,
        ToolErrorDetails,
    )

    calls = []

    def fake_rag_tool(request_json):
        request = RetrievalRequest.model_validate_json(request_json)
        calls.append(request.request_id)

        return ToolError(
            correlation_id=request.correlation_id,
            error=ToolErrorBody(
                code="INVALID_TOOL_MODE",
                message="Unsupported retrieval mode",
                retryable=False,
                details=ToolErrorDetails(
                    request_id=request.request_id,
                    incident_id=request.incident_id,
                ),
            ),
        ).model_dump_json()

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )

    graph = build_graph()

    result = graph.invoke({
        "incident_id": "INC-006",
        "alert": {
            "title": "Suspicious Authentication",
            "severity": "high",
        },
    }, config={"configurable": {"thread_id": "INC-006"}})

    assert len(calls) == 1
    assert result["retry_count"] == 0
    assert result["requires_human_review"] is True
    assert "INVALID_TOOL_MODE" in result["errors"]
    assert result["status"] == "investigation_failed"
    assert "recommended_actions" not in result


def test_checkpoint_saves_incident_state():
    from agents.graph import build_graph

    graph = build_graph()

    config = {
        "configurable": {
            "thread_id": "test-checkpoint-007"
        }
    }

    graph.invoke(
        {
            "incident_id": "INC-007",
            "alert": {
                "title": "Low severity security alert",
                "severity": "low",
            },
        },
        config=config,
    )

    snapshot = graph.get_state(config)

    assert snapshot.values["incident_id"] == "INC-007"
    assert snapshot.values["severity"] == "low"
    assert snapshot.values["status"] == "triaged"
    assert snapshot.config is not None
