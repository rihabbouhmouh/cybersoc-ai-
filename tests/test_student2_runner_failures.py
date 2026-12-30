
from datetime import datetime, timezone

import pytest

from agents.langgraph_runner import LangGraphRunner

from contracts.models import (
    AlertEvent,
    InvestigationRequest,
)

from rag.contracts import (
    RetrievalRequest,
    RetrievalResult,
)

from rag.tool_contracts import (
    ToolError,
    ToolErrorBody,
    ToolErrorDetails,
)


def make_inputs():
    """Build synthetic backend inputs for testing."""

    now = datetime.now(timezone.utc)

    alert = AlertEvent.model_validate({
        "correlation_id": "corr-failure-test",
        "event_id": "evt-failure-test",
        "source": "simulator",
        "occurred_at": now,
        "alert": {
            "external_id": "external-test",
            "title": "Synthetic SSH Alert",
            "severity": "high",
            "rule_id": "rule-test",
            "summary": "Test authentication failures",
        },
    })

    request = InvestigationRequest.model_validate({
        "correlation_id": "corr-failure-test",
        "investigation_id": "inv-failure-test",
        "incident_id": "inc-failure-test",
        "alert_ids": ["evt-failure-test"],
        "requested_at": now,
        "mode": "vector_rag",
        "model_id": "test-fixture-only",
        "requested_by": "system",
    })

    return now, request, [alert]


def test_runner_rejects_missing_metadata(monkeypatch):
    """Completed investigation requires verified metadata."""

    now, request, alerts = make_inputs()

    def fake_rag_tool(request_json):
        rag_request = RetrievalRequest.model_validate_json(
            request_json
        )

        return RetrievalResult(
            **rag_request.model_dump(),
            result={"evidence": []},
        ).model_dump_json()

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )

    # Explicitly test behavior with Qwen disabled.
    monkeypatch.setenv("CYBERSOC_ENABLE_QWEN", "false")

    # No metadata provider is configured.
    runner = LangGraphRunner()

    events = []

    with pytest.raises(
        ValueError,
        match="Verified investigation metadata is required",
    ):
        runner.run(
            request=request,
            alerts=alerts,
            now=now,
            emit=lambda agent, message: events.append(
                (agent, message)
            ),
        )

    assert [agent for agent, _ in events] == [
        "triage",
        "investigation",
        "response",
    ]


def test_runner_handles_retrieval_failure(monkeypatch):
    """Retrieval failure must not generate action proposals."""

    # This test validates Runner/RAG, not Qwen inference.
    monkeypatch.setenv("CYBERSOC_ENABLE_QWEN", "false")

    now, request, alerts = make_inputs()

    def fake_rag_tool(request_json):
        rag_request = RetrievalRequest.model_validate_json(
            request_json
        )

        return ToolError(
            correlation_id=rag_request.correlation_id,
            error=ToolErrorBody(
                code="RETRIEVAL_TIMEOUT",
                message="Synthetic retrieval timeout",
                retryable=False,
                details=ToolErrorDetails(
                    request_id=rag_request.request_id,
                    incident_id=rag_request.incident_id,
                ),
            ),
        ).model_dump_json()

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )

    # Failure results do not require model classification.
    runner = LangGraphRunner()

    events = []

    outcome = runner.run(
        request=request,
        alerts=alerts,
        now=now,
        emit=lambda agent, message: events.append(
            (agent, message)
        ),
    )

    assert outcome.result.status.value == "failed"
    assert outcome.result.incident_id == "inc-failure-test"

    assert outcome.evidence == []
    assert outcome.proposals == []

    assert outcome.result.evidence_ids == []
    assert outcome.result.action_proposal_ids == []

    # Response must be skipped after investigation failure.
    assert [agent for agent, _ in events] == [
        "triage",
        "investigation",
    ]

    # Progress messages must not expose raw alert text.
    for agent, message in events:
        assert "Test authentication failures" not in message
        assert "Synthetic SSH Alert" not in message
