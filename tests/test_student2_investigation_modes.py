
import pytest

from agents import investigation
from agents.investigation import (
    INVESTIGATION_MODE_MAPPING,
    investigation_agent,
)
from rag.contracts import RetrievalRequest
from rag.tool_contracts import ToolError


@pytest.mark.parametrize(
    "investigation_mode, expected_rag_mode",
    [
        ("no_rag", "no_rag"),
        ("vector_rag", "vector"),
        ("graph_rag", "graph"),
        ("hybrid_rag", "hybrid"),
    ],
)
def test_investigation_mode_mapping(
    investigation_mode,
    expected_rag_mode,
):
    assert (
        INVESTIGATION_MODE_MAPPING[investigation_mode]
        == expected_rag_mode
    )


def test_invalid_investigation_mode():
    result = investigation_agent(
        {
            "incident_id": "INC-TEST-001",
            "investigation_mode": "unknown_mode",
        }
    )

    assert result["status"] == "investigation_failed"
    assert result["requires_human_review"] is True
    assert "INVALID_INVESTIGATION_MODE" in result["errors"]


def test_default_investigation_mode():
    assert INVESTIGATION_MODE_MAPPING["no_rag"] == "no_rag"


@pytest.mark.parametrize(
    "investigation_mode, expected_rag_mode",
    [
        (None, "no_rag"),
        ("vector_rag", "vector"),
        ("graph_rag", "graph"),
        ("hybrid_rag", "hybrid"),
    ],
)
def test_agent_sends_correct_rag_mode(
    monkeypatch,
    investigation_mode,
    expected_rag_mode,
):
    captured = {}

    def fake_rag_tool(request_json):
        request = RetrievalRequest.model_validate_json(
            request_json
        )

        captured["mode"] = request.mode

        error = ToolError.model_validate(
            {
                "schema_version": "1.0",
                "correlation_id": request.correlation_id,
                "error": {
                    "code": "RETRIEVAL_UNAVAILABLE",
                    "message": "Simulated retrieval failure",
                    "retryable": False,
                    "details": {},
                },
            }
        )

        return error.model_dump_json()

    monkeypatch.setattr(
        investigation,
        "rag_tool",
        fake_rag_tool,
    )

    state = {
        "incident_id": "INC-TEST-002",
        "alert": {
            "title": "SSH brute force",
        },
    }

    if investigation_mode is not None:
        state["investigation_mode"] = investigation_mode

    result = investigation_agent(state)

    assert captured["mode"] == expected_rag_mode
    assert result["status"] == "investigation_failed"
    assert result["requires_human_review"] is True
    assert "RETRIEVAL_UNAVAILABLE" in result["errors"]
    assert result["retry_count"] == 0
