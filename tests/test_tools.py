import json
import subprocess
import sys

import pytest

from rag.contracts import EvidenceResult, RetrievalRequest, RetrievalResult
from rag.tools import call_tool, rag_tool, knowledge_graph_tool


def request(**changes):
    return RetrievalRequest(**(dict(correlation_id="corr-tool", request_id="ret-tool", incident_id="inc-tool",
                                   query="test", mode="no_rag", top_k=3, trace_id="trace-tool") | changes))


def test_real_no_rag_worker_roundtrip():
    req = request()
    result = RetrievalResult.model_validate_json(rag_tool(req.model_dump_json()))
    assert result.request_id == req.request_id
    assert result.trace_id == req.trace_id
    assert result.result.evidence == []


def test_invalid_input_is_not_echoed():
    result = json.loads(rag_tool('{"query":"SECRET-DO-NOT-ECHO"}'))
    assert result["error"]["code"] == "INVALID_RETRIEVAL_REQUEST"
    assert "SECRET" not in json.dumps(result)


def test_role_rejects_wrong_mode_before_starting_worker(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("worker should not start")
    monkeypatch.setattr("rag.tools.subprocess.run", fail)
    assert json.loads(knowledge_graph_tool(request().model_dump_json()))["error"]["code"] == "INVALID_TOOL_MODE"
    assert json.loads(rag_tool(request(mode="graph").model_dump_json()))["error"]["code"] == "INVALID_TOOL_MODE"


def test_real_subprocess_deadline_is_enforced(monkeypatch):
    original_run = subprocess.run
    def slow(*args, **kwargs):
        return original_run([sys.executable, "-c", "import time; time.sleep(3)"], **kwargs)
    monkeypatch.setattr("rag.tools.subprocess.run", slow)
    result = json.loads(call_tool(request().model_dump_json(), deadline_seconds=.05))
    assert result["error"]["code"] == "RETRIEVAL_TIMEOUT"
    assert result["error"]["retryable"] is True
    assert result["correlation_id"] == "corr-tool"


def test_worker_error_is_sanitized(monkeypatch):
    monkeypatch.setattr("rag.tools.subprocess.run", lambda *a, **k: subprocess.CompletedProcess([], 1, "", "password=SECRET"))
    result = rag_tool(request().model_dump_json())
    assert "SECRET" not in result
    assert json.loads(result)["error"]["code"] == "RETRIEVAL_INTERNAL_ERROR"


def test_mismatched_worker_result_rejected(monkeypatch):
    wrong = RetrievalResult(**request(incident_id="other").model_dump(), result=EvidenceResult(evidence=[]))
    monkeypatch.setattr("rag.tools.subprocess.run", lambda *a, **k: subprocess.CompletedProcess([], 0, wrong.model_dump_json(), ""))
    result = json.loads(rag_tool(request().model_dump_json()))
    assert result["error"]["code"] == "RETRIEVAL_VALIDATION_FAILED"


def test_worker_propagates_sanitized_backend_failure(monkeypatch):
    from rag.tool_worker import execute
    def unavailable(req):
        raise ConnectionError("credentials=SECRET")
    monkeypatch.setattr("rag.service.retrieve", unavailable)
    result = execute(request())
    assert result.error.code == "RETRIEVAL_UNAVAILABLE"
    assert "SECRET" not in result.model_dump_json()


@pytest.mark.parametrize("deadline", [0, 121])
def test_deadline_configuration_bounds(deadline):
    with pytest.raises(ValueError):
        call_tool(request().model_dump_json(), deadline_seconds=deadline)
