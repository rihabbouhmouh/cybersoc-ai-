from agents.graph import build_graph


def test_high_severity_workflow():
    graph = build_graph()

    result = graph.invoke({
        "incident_id": "INC-001",
        "correlation_id": "corr-001",
        "alert": {"severity": "high"}
    }, config={"configurable": {"thread_id": "INC-001"}})

    assert result["severity"] == "high"
    assert result["status"] == "response_review_required"
    assert "investigation_summary" in result
    assert result["evidence_ids"] == []
    assert result["recommended_actions"] == []
    assert result["requires_human_review"] is True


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
        "correlation_id": "corr-004",
        "alert": {
            "title": "SSH Brute Force",
            "severity": "high",
        },
    }, config={"configurable": {"thread_id": "INC-004"}})

    assert len(calls) == 2
    assert result["evidence_ids"] == []
    assert result["recommended_actions"] == []
    assert result["requires_human_review"] is True
    assert result["status"] == "response_review_required"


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


def test_threat_intelligence_integration(monkeypatch):
    from rag.contracts import RetrievalRequest, RetrievalResult
    from threat_intel.contracts import (
        EnrichmentRequest,
        EnrichmentResult,
    )
    from datetime import datetime, timezone

    calls = []

    def fake_rag_tool(request_json):
        request = RetrievalRequest.model_validate_json(request_json)
        return RetrievalResult(
            **request.model_dump(),
            result={"evidence": []},
        ).model_dump_json()

    def fake_threat_intelligence_tool(request_json):
        request = EnrichmentRequest.model_validate_json(request_json)
        calls.append(request.cve_id)

        record = {
            "cve_id": request.cve_id,
            "state": "PUBLISHED",
            "title": "Synthetic CVE test",
            "description": "Test enrichment record",
            "source_url": (
                "https://cveawg.mitre.org/api/cve/"
                + request.cve_id
            ),
            "content_kind": "project_authored_summary",
            "fetched_at": datetime.now(timezone.utc),
            "raw_sha256": "a" * 64,
        }

        return EnrichmentResult(
            **request.model_dump(),
            result={
                "record": record,
                "cache_hit": False,
            },
        ).model_dump_json()

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )
    monkeypatch.setattr(
        "agents.investigation.threat_intelligence_tool",
        fake_threat_intelligence_tool,
    )

    graph = build_graph()

    result = graph.invoke(
        {
            "incident_id": "INC-008",
            "correlation_id": "corr-008",
            "alert": {
                "title": "Synthetic vulnerability alert",
                "severity": "high",
                "cve_id": "CVE-2021-44228",
            },
        },
        config={
            "configurable": {
                "thread_id": "test-ti-integration-008"
            }
        },
    )

    assert calls == ["CVE-2021-44228"]
    assert result["threat_intelligence_status"] == "success"
    assert result["threat_intelligence"]["cve_id"] == "CVE-2021-44228"
    assert result["evidence_ids"] == []
    assert result["recommended_actions"] == []
    assert result["requires_human_review"] is True
    assert result["status"] == "response_review_required"


def test_no_cve_skips_threat_intelligence(monkeypatch):
    from rag.contracts import RetrievalRequest, RetrievalResult

    ti_calls = []

    def fake_rag_tool(request_json):
        request = RetrievalRequest.model_validate_json(request_json)

        return RetrievalResult(
            **request.model_dump(),
            result={"evidence": []},
        ).model_dump_json()

    def fake_threat_intelligence_tool(request_json):
        ti_calls.append(request_json)
        raise AssertionError(
            "Threat Intelligence should not be called without a CVE"
        )

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )

    monkeypatch.setattr(
        "agents.investigation.threat_intelligence_tool",
        fake_threat_intelligence_tool,
    )

    graph = build_graph()

    result = graph.invoke(
        {
            "incident_id": "INC-009",
            "correlation_id": "corr-009",
            "alert": {
                "title": "SSH Brute Force",
                "severity": "high",
                "description": "Multiple failed SSH logins",
            },
        },
        config={
            "configurable": {
                "thread_id": "test-no-cve-009"
            }
        },
    )

    assert ti_calls == []
    assert result["threat_intelligence_status"] == "not_applicable"
    assert result["evidence_ids"] == []
    assert result["recommended_actions"] == []
    assert result["requires_human_review"] is True
    assert result["status"] == "response_review_required"
