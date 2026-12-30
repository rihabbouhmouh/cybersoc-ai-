
"""Tests for optional Qwen integration in LangGraph."""

from uuid import uuid4

from agents.graph import build_graph


def make_state(severity):
    return {
        "incident_id": "INC-QWEN-TEST",
        "investigation_mode": "no_rag",
        "alert": {
            "title": "SSH Login Attempts",
            "severity": severity,
            "description": "120 failed SSH logins",
            "source_ip": "203.0.113.10",
        },
    }


def run_until_investigation(graph, severity):
    config = {
        "configurable": {
            "thread_id": str(uuid4())
        }
    }

    graph.invoke(
        make_state(severity),
        config=config,
        interrupt_before=["investigation"],
    )

    return graph.get_state(config)


def test_high_severity_runs_qwen():
    def fake_classifier(state):
        return {
            "classification": "suspected_brute_force",
            "next_check": "Review SSH authentication logs",
        }

    graph = build_graph(
        classifier_node=fake_classifier
    )

    snapshot = run_until_investigation(
        graph, "high"
    )

    assert snapshot.values["severity"] == "high"
    assert snapshot.values["classification"] == (
        "suspected_brute_force"
    )
    assert snapshot.values["next_check"] == (
        "Review SSH authentication logs"
    )
    assert "confidence" not in snapshot.values
    assert "investigation" in snapshot.next


def test_low_severity_skips_qwen():
    def forbidden_classifier(state):
        raise AssertionError(
            "Qwen must not run for low severity"
        )

    graph = build_graph(
        classifier_node=forbidden_classifier
    )

    snapshot = run_until_investigation(
        graph, "low"
    )

    assert snapshot.values["severity"] == "low"
    assert "classification" not in snapshot.values
    assert snapshot.next == ()


def test_original_workflow_without_qwen():
    graph = build_graph()

    snapshot = run_until_investigation(
        graph, "high"
    )

    assert snapshot.values["severity"] == "high"
    assert "classification" not in snapshot.values
    assert "investigation" in snapshot.next

def test_qwen_failure_stops_workflow():
    import pytest
    from agents.qwen_classifier import QwenClassificationError

    def failing_classifier(state):
        raise QwenClassificationError(
            "Qwen model server is unavailable"
        )

    graph = build_graph(
        classifier_node=failing_classifier
    )

    config = {
        "configurable": {
            "thread_id": str(uuid4())
        }
    }

    with pytest.raises(
        QwenClassificationError,
        match="unavailable",
    ):
        graph.invoke(
            make_state("high"),
            config=config,
        )

    snapshot = graph.get_state(config)

    # The workflow must not invent a classification.
    assert "classification" not in snapshot.values

    # Investigation must not have run.
    assert "investigation_summary" not in snapshot.values

def test_runner_propagates_qwen_failure(monkeypatch):
    """A Qwen failure must propagate out of LangGraphRunner.run()."""

    from datetime import datetime, timezone
    from types import SimpleNamespace
    from urllib.error import URLError

    import pytest

    from agents.langgraph_runner import LangGraphRunner
    from agents.qwen_classifier import QwenClassificationError

    # Enable Qwen for this test only.
    monkeypatch.setenv("CYBERSOC_ENABLE_QWEN", "true")

    # Isolate this test from the backend input contracts.
    monkeypatch.setattr(
        "agents.langgraph_runner.prepare_runner_state",
        lambda request, alerts: make_state("high"),
    )

    # Simulate an unavailable Qwen server.
    def unavailable_server(request, timeout):
        raise URLError("Connection refused")

    monkeypatch.setattr(
        "agents.qwen_classifier.urlopen",
        unavailable_server,
    )

    runner = LangGraphRunner()

    assert runner.enable_qwen is True

    request = SimpleNamespace(
        investigation_id=str(uuid4())
    )

    with pytest.raises(
        QwenClassificationError,
        match="unavailable",
    ):
        runner.run(
            request=request,
            alerts=[],
            now=datetime.now(timezone.utc),
            emit=lambda step, message: None,
        )

def test_runner_passes_qwen_timeout(monkeypatch):
    """Verify that Runner passes the configured timeout to Qwen."""

    from datetime import datetime, timezone
    from types import SimpleNamespace
    from urllib.error import URLError

    import pytest

    from agents.langgraph_runner import LangGraphRunner
    from agents.qwen_classifier import QwenClassificationError

    # Enable Qwen only for this test.
    monkeypatch.setenv("CYBERSOC_ENABLE_QWEN", "true")
    monkeypatch.setenv("QWEN_TIMEOUT_SECONDS", "7.5")

    # Prepare an isolated high-severity incident.
    monkeypatch.setattr(
        "agents.langgraph_runner.prepare_runner_state",
        lambda request, alerts: make_state("high"),
    )

    captured_timeouts = []

    # Simulate the HTTP call and record its timeout.
    def fake_urlopen(request, timeout):
        captured_timeouts.append(timeout)
        raise URLError("Simulated connection failure")

    monkeypatch.setattr(
        "agents.qwen_classifier.urlopen",
        fake_urlopen,
    )

    runner = LangGraphRunner()

    assert runner.enable_qwen is True
    assert runner.qwen_timeout_seconds == 7.5

    request = SimpleNamespace(
        investigation_id=str(uuid4())
    )

    with pytest.raises(
        QwenClassificationError,
        match="unavailable",
    ):
        runner.run(
            request=request,
            alerts=[],
            now=datetime.now(timezone.utc),
            emit=lambda step, message: None,
        )

    # Verify the actual timeout passed to the HTTP client.
    assert captured_timeouts == [7.5]


def test_runner_without_provider_returns_needs_review(monkeypatch):
    """A provisional Qwen classification requires analyst review."""
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from agents.langgraph_runner import LangGraphRunner

    monkeypatch.setenv("CYBERSOC_ENABLE_QWEN", "true")

    def prepare_state(request, alerts):
        state = make_state("high")
        state["incident_id"] = "inc-qwen-review-001"
        state["investigation_id"] = request.investigation_id
        state["correlation_id"] = "corr-qwen-review-001"
        return state

    monkeypatch.setattr(
        "agents.langgraph_runner.prepare_runner_state",
        prepare_state,
    )

    monkeypatch.setattr(
        "agents.langgraph_runner.classify_with_qwen",
        lambda state, **kwargs: {
            "classification": "suspected_brute_force",
            "next_check": "Review SSH authentication logs",
        },
    )

    runner = LangGraphRunner()
    assert runner.metadata_provider is None

    request = SimpleNamespace(
        investigation_id="inv-qwen-review-001",
        model_id="qwen-soc-v1",
    )

    outcome = runner.run(
        request,
        [],
        datetime.now(timezone.utc),
        lambda agent, message: None,
    )

    result = outcome.result

    assert result.status.value == "needs_review"
    assert result.classification == "suspected_brute_force"
    assert result.confidence is None
    assert result.completed_at is not None
    assert result.evidence_ids == [
        e.evidence_id for e in outcome.evidence
    ]
    assert result.action_proposal_ids == [
        p.action_id for p in outcome.proposals
    ]

def test_runner_handles_qwen_http_timeout(monkeypatch):
    """B09: A simulated HTTP timeout must stop Qwen classification safely."""

    from datetime import datetime, timezone
    from types import SimpleNamespace

    import pytest

    from agents.langgraph_runner import LangGraphRunner
    from agents.qwen_classifier import QwenClassificationError

    monkeypatch.setenv("CYBERSOC_ENABLE_QWEN", "true")
    monkeypatch.setenv("QWEN_TIMEOUT_SECONDS", "7.5")

    monkeypatch.setattr(
        "agents.langgraph_runner.prepare_runner_state",
        lambda request, alerts: make_state("high"),
    )

    received_timeouts = []

    def timed_out_server(request, timeout):
        received_timeouts.append(timeout)
        raise TimeoutError("B09 simulated HTTP timeout")

    monkeypatch.setattr(
        "agents.qwen_classifier.urlopen",
        timed_out_server,
    )

    runner = LangGraphRunner()

    request = SimpleNamespace(
        investigation_id=str(uuid4())
    )

    with pytest.raises(
        QwenClassificationError,
        match="unavailable",
    ) as exc_info:
        runner.run(
            request=request,
            alerts=[],
            now=datetime.now(timezone.utc),
            emit=lambda step, message: None,
        )

    assert received_timeouts == [7.5]
    assert isinstance(exc_info.value.__cause__, TimeoutError)
