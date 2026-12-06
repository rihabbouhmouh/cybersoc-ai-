
"""Tests for Student 2 Qwen classification adapter."""

import json
from urllib.error import URLError

import pytest

from agents.qwen_classifier import (
    QwenClassificationError,
    classify_with_qwen,
)


@pytest.fixture
def incident_state():
    return {
        "alert": {
            "title": "SSH Brute Force",
            "severity": "high",
            "description": "120 failed SSH logins in 5 minutes",
            "source_ip": "203.0.113.10",
            "target_host_id": "host-01",
            "rule_id": "SSH-001",
        }
    }


def mock_model_response(monkeypatch, content):
    """Simulate the HTTP response without calling Qwen."""

    response_bytes = json.dumps({
        "choices": [
            {"message": {"content": content}}
        ]
    }).encode("utf-8")

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self, size):
            return response_bytes[:size]

    def fake_urlopen(request, timeout):
        assert timeout > 0
        assert request.get_method() == "POST"
        return FakeResponse()

    monkeypatch.setattr(
        "agents.qwen_classifier.urlopen",
        fake_urlopen,
    )


def test_valid_classification(monkeypatch, incident_state):
    mock_model_response(
        monkeypatch,
        json.dumps({
            "classification": "suspected_brute_force",
            "next_check": "Review SSH authentication logs",
        }),
    )

    result = classify_with_qwen(incident_state)

    assert result["classification"] == "suspected_brute_force"
    assert result["next_check"] == "Review SSH authentication logs"
    assert "confidence" not in result


@pytest.mark.parametrize(
    "content",
    [
        "This is not JSON",
        json.dumps({
            "classification": "unknown_attack",
            "next_check": "Review logs",
        }),
        json.dumps({
            "classification": "suspected_brute_force",
            "next_check": "",
        }),
        json.dumps({
            "classification": "suspected_brute_force",
            "next_check": "Review logs",
            "confidence": 0.99,
        }),
        json.dumps({
            "classification": "suspected_brute_force",
        }),
        "[]",
    ],
)
def test_rejects_invalid_model_output(
    monkeypatch, incident_state, content
):
    mock_model_response(monkeypatch, content)

    with pytest.raises(QwenClassificationError):
        classify_with_qwen(incident_state)


def test_rejects_missing_alert():
    with pytest.raises(
        QwenClassificationError,
        match="valid alert",
    ):
        classify_with_qwen({})


def test_handles_unavailable_server(monkeypatch, incident_state):
    def fake_urlopen(request, timeout):
        raise URLError("Connection refused")

    monkeypatch.setattr(
        "agents.qwen_classifier.urlopen",
        fake_urlopen,
    )

    with pytest.raises(
        QwenClassificationError,
        match="unavailable",
    ):
        classify_with_qwen(incident_state)


def test_rejects_oversized_response(monkeypatch, incident_state):
    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def read(self, size):
            return b"x" * size

    monkeypatch.setattr(
        "agents.qwen_classifier.urlopen",
        lambda request, timeout: FakeResponse(),
    )

    with pytest.raises(
        QwenClassificationError,
        match="too large",
    ):
        classify_with_qwen(incident_state)
