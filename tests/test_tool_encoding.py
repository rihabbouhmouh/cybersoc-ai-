import json
import subprocess
import sys

from rag.contracts import RetrievalRequest, RetrievalResult
from rag.tools import call_tool


def test_utf8_request_and_evidence_survive_non_utf8_parent_environment(monkeypatch):
    original = subprocess.run
    code = """import sys
from datetime import datetime, timezone
from rag.contracts import RetrievalRequest, RetrievalResult, EvidenceResult, Evidence
request = RetrievalRequest.model_validate_json(sys.stdin.read())
result = RetrievalResult(**request.model_dump(), result=EvidenceResult(evidence=[Evidence(
    evidence_id='encoding-fixture', source_type='mitre', source_ref='T1110',
    text_excerpt=request.query, score=1., retrieved_at=datetime.now(timezone.utc))]))
print(result.model_dump_json(exclude_none=True))
"""
    def worker(*args, **kwargs):
        assert kwargs["env"]["PYTHONIOENCODING"] == "utf-8"
        return original([sys.executable, "-c", code], **kwargs)
    monkeypatch.setenv("PYTHONIOENCODING", "cp1252")
    monkeypatch.setattr("rag.tools.subprocess.run", worker)
    request = RetrievalRequest(correlation_id="encoding-test", request_id="encoding-test",
        incident_id="fixture", query="Attacker\u2019s credentials \u2014 \u8d26\u6237", mode="vector", top_k=1)
    result = RetrievalResult.model_validate_json(call_tool(request.model_dump_json()))
    assert result.result.evidence[0].text_excerpt == request.query


def test_absent_worker_output_is_sanitized(monkeypatch):
    monkeypatch.setattr("rag.tools.subprocess.run", lambda *a, **k: subprocess.CompletedProcess([], 0, None, None))
    request = RetrievalRequest(correlation_id="encoding-test", request_id="encoding-test",
        incident_id="fixture", query="example", mode="no_rag")
    result = json.loads(call_tool(request.model_dump_json()))
    assert result["error"]["code"] == "RETRIEVAL_INTERNAL_ERROR"
