
from datetime import datetime, timezone

from agents.langgraph_runner import LangGraphRunner
from contracts.models import (
    ActionProposal,
    AlertEvent,
    InvestigationRequest,
)
from rag.contracts import RetrievalRequest, RetrievalResult


def test_langgraph_runner_success(monkeypatch):
    """Test runner output and safe progress events."""

    # This test validates Runner/RAG, not Qwen inference.
    monkeypatch.setenv("CYBERSOC_ENABLE_QWEN", "false")

    now = datetime.now(timezone.utc)

    # Synthetic backend alert
    alert = AlertEvent.model_validate({
        "correlation_id": "corr-runner-001",
        "event_id": "evt-runner-001",
        "source": "simulator",
        "occurred_at": now,
        "alert": {
            "external_id": "external-001",
            "title": "SSH Brute Force",
            "severity": "high",
            "rule_id": "rule-001",
            "summary": "Synthetic authentication failures",
        },
    })

    # Synthetic backend investigation request
    request = InvestigationRequest.model_validate({
        "correlation_id": "corr-runner-001",
        "investigation_id": "inv-runner-001",
        "incident_id": "inc-runner-001",
        "alert_ids": ["evt-runner-001"],
        "requested_at": now,
        "mode": "vector_rag",
        "model_id": "test-fixture-only",
        "requested_by": "system",
    })

    # Mock Student 3 retrieval boundary
    def fake_rag_tool(request_json):
        rag_request = RetrievalRequest.model_validate_json(
            request_json
        )

        assert rag_request.mode == "vector"

        return RetrievalResult(
            **rag_request.model_dump(),
            result={
                "evidence": [
                    {
                        "evidence_id": "ev-runner-001",
                        "source_type": "test_fixture",
                        "source_ref": "fixture-001",
                        "text_excerpt": (
                            "Synthetic SSH security evidence."
                        ),
                        "score": 0.95,
                        "retrieved_at": now,
                    }
                ]
            },
        ).model_dump_json()

    monkeypatch.setattr(
        "agents.investigation.rag_tool",
        fake_rag_tool,
    )

    # Capture frontend progress messages
    events = []

    def fake_emit(agent_name, message):
        events.append((agent_name, message))

    # Test-only metadata, not a real model prediction
    runner = LangGraphRunner(
        metadata_provider=lambda state: (
            "suspected_brute_force",
            0.86,
        )
    )

    outcome = runner.run(
        request=request,
        alerts=[alert],
        now=now,
        emit=fake_emit,
    )

    # Validate investigation result
    assert outcome.result.status.value == "completed"
    assert outcome.result.incident_id == "inc-runner-001"
    assert outcome.result.model_id == "test-fixture-only"

    # Validate returned evidence
    assert len(outcome.evidence) == 1
    assert outcome.evidence[0].evidence_id == "ev-runner-001"

    # Validate action proposal
    assert len(outcome.proposals) == 1

    proposal = ActionProposal.model_validate(
        outcome.proposals[0]
    )

    assert proposal.action_type.value == "create_ticket"
    assert proposal.approval_required is True
    assert proposal.evidence_ids == ["ev-runner-001"]

    # Validate proposal references
    assert outcome.result.action_proposal_ids == [
        proposal.action_id
    ]

    # Validate progress events
    assert [agent for agent, _ in events] == [
        "triage",
        "investigation",
        "response",
    ]

    # No raw alert or evidence text in progress messages
    for agent, message in events:
        assert "Synthetic authentication failures" not in message
        assert "Synthetic SSH security evidence" not in message
        assert "SSH Brute Force" not in message
