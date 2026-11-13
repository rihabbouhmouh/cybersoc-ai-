import json

import pytest

from rag.contracts import RetrievalRequest
from rag.telemetry import observe, summarize, fingerprint


def request():
    return RetrievalRequest(correlation_id="PRIVATE-CORRELATION", request_id="PRIVATE-REQUEST",
        incident_id="PRIVATE-INCIDENT", trace_id="PRIVATE-TRACE", query="credential=DO-NOT-LOG", mode="no_rag")


def test_disabled_telemetry_has_no_side_effect_or_response_change(monkeypatch):
    monkeypatch.setenv("CYBERSOC_TOOL_TELEMETRY", "0")
    monkeypatch.setattr("rag.telemetry.append_event", lambda event: pytest.fail("Disabled telemetry wrote data"))
    @observe("retrieval", RetrievalRequest)
    def operation(raw):
        return '{"result":{"evidence":[]}}'
    assert operation(request().model_dump_json()) == '{"result":{"evidence":[]}}'


def test_enabled_telemetry_contains_no_raw_inputs_or_ids(monkeypatch):
    monkeypatch.setenv("CYBERSOC_TOOL_TELEMETRY", "1")
    events = []
    monkeypatch.setattr("rag.telemetry.append_event", events.append)
    @observe("retrieval", RetrievalRequest)
    def operation(raw):
        return '{"result":{"evidence":[{"evidence_id":"PRIVATE-EVIDENCE"}]}}'
    operation(request().model_dump_json())
    serialized = events[0].model_dump_json()
    assert "PRIVATE" not in serialized and "DO-NOT-LOG" not in serialized
    assert events[0].request_id_sha256 == fingerprint("PRIVATE-REQUEST")
    assert events[0].evidence_count == 1
    assert events[0].duration_ms >= 0


def test_failure_codes_and_exceptions_are_sanitized_and_propagated(monkeypatch):
    monkeypatch.setenv("CYBERSOC_TOOL_TELEMETRY", "1")
    events = []
    monkeypatch.setattr("rag.telemetry.append_event", events.append)
    @observe("retrieval", RetrievalRequest)
    def failure(raw):
        return '{"error":{"code":"RETRIEVAL_TIMEOUT","message":"SECRET"}}'
    @observe("retrieval", RetrievalRequest)
    def exception(raw):
        raise ValueError("SECRET")
    failure(request().model_dump_json())
    with pytest.raises(ValueError, match="SECRET"):
        exception(request().model_dump_json())
    assert events[0].error_code == "RETRIEVAL_TIMEOUT"
    assert events[1].error_code == "TOOL_EXCEPTION"
    assert "SECRET" not in "".join(event.model_dump_json() for event in events)


def test_sink_failure_preserves_tool_result_and_emits_sanitized_warning(monkeypatch, caplog):
    monkeypatch.setenv("CYBERSOC_TOOL_TELEMETRY", "1")
    def broken(event):
        raise OSError("SECRET-PATH")
    monkeypatch.setattr("rag.telemetry.append_event", broken)
    @observe("retrieval", RetrievalRequest)
    def operation(raw):
        return '{"result":{"evidence":[]}}'
    assert "result" in operation(request().model_dump_json())
    assert "could not be persisted" in caplog.text
    assert "SECRET-PATH" not in caplog.text


def test_local_event_append_and_low_cardinality_summary(monkeypatch, tmp_path):
    monkeypatch.setenv("CYBERSOC_TOOL_TELEMETRY", "1")
    path = tmp_path / "events.jsonl"
    monkeypatch.setattr("rag.telemetry.ROOT", tmp_path)
    monkeypatch.setattr("rag.telemetry.EVENT_PATH", path)
    @observe("retrieval", RetrievalRequest)
    def operation(raw):
        return '{"result":{"evidence":[]}}'
    operation(request().model_dump_json())
    operation(request().model_dump_json())
    result = summarize(path)
    assert result["event_count"] == 2
    assert len(result["groups"]) == 1
    assert result["groups"][0]["count"] == 2
    assert "sha256" not in json.dumps(result)


def test_unknown_error_code_is_not_logged_verbatim(monkeypatch):
    monkeypatch.setenv("CYBERSOC_TOOL_TELEMETRY", "1")
    events = []
    monkeypatch.setattr("rag.telemetry.append_event", events.append)
    @observe("retrieval", RetrievalRequest)
    def operation(raw):
        return '{"error":{"code":"SECRET-CODE"}}'
    operation(request().model_dump_json())
    assert events[0].error_code == "UNCLASSIFIED_ERROR"


def test_invalid_log_is_not_silently_summarized(tmp_path):
    path = tmp_path / "bad.jsonl"
    path.write_text('{"query":"private"}\n')
    with pytest.raises(ValueError):
        summarize(path)
