import pytest

from evaluation import tool_latency as timing
from rag.contracts import RetrievalRequest, RetrievalResult, EvidenceResult
from rag.tools import error_result


def test_failures_are_counted_and_excluded_only_from_success_percentiles(monkeypatch):
    calls = []
    def tool(raw, **kwargs):
        req = RetrievalRequest.model_validate_json(raw)
        calls.append(req)
        if len(calls) == 2:
            return error_result(req, "RETRIEVAL_TIMEOUT", "Retrieval deadline exceeded", True).model_dump_json()
        return RetrievalResult(**req.model_dump(), result=EvidenceResult(evidence=[])).model_dump_json()
    monkeypatch.setattr(timing, "call_tool", tool)
    ticks = iter([0, .1, 1, 1.2, 2, 2.3])
    monkeypatch.setattr(timing, "perf_counter", lambda: next(ticks))
    result = timing.benchmark(rounds=2, case_limit=1)
    assert result["first_call"]["latency_ms"] == pytest.approx(100)
    assert result["summary"]["attempts"] == 2
    assert result["summary"]["failures"] == 1
    assert result["summary"]["successful_p50_ms"] == pytest.approx(300)
    assert result["summary"]["all_outcomes_p50_ms"] == pytest.approx(250)
    assert len({req.request_id for req in calls}) == 3
    assert len({req.correlation_id for req in calls}) == 1


def test_all_errors_do_not_produce_success_latency(monkeypatch):
    def tool(raw, **kwargs):
        return error_result(RetrievalRequest.model_validate_json(raw),
            "RETRIEVAL_TIMEOUT", "Retrieval deadline exceeded", True).model_dump_json()
    monkeypatch.setattr(timing, "call_tool", tool)
    result = timing.benchmark(rounds=1, case_limit=1)
    assert result["summary"]["successful_p95_ms"] is None
    assert result["summary"]["failures"] == 1
    assert result["first_call"]["success"] is False


@pytest.mark.parametrize("changes", [{"rounds": 0}, {"case_limit": 13}, {"mode": "invalid"}, {"deadline_seconds": 121}])
def test_invalid_bounds_never_start_worker(monkeypatch, changes):
    monkeypatch.setattr(timing, "call_tool", lambda *a, **k: pytest.fail("worker started"))
    with pytest.raises(ValueError):
        timing.benchmark(**changes)
