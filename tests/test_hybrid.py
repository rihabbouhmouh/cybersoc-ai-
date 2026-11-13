from datetime import datetime, timezone

import pytest

from rag.contracts import Evidence, EvidenceResult, RetrievalRequest, RetrievalResult
from rag.hybrid import candidate_limit, fuse, retrieve_hybrid


def evidence(key, score=.8):
    return Evidence(evidence_id=key, source_type="mitre", source_ref=key,
                    text_excerpt=f"Evidence for {key}", score=score,
                    retrieved_at=datetime.now(timezone.utc))


def request(**changes):
    return RetrievalRequest(**(dict(correlation_id="c", request_id="r", incident_id="i",
        query="test", mode="hybrid", top_k=3, trace_id="trace-1") | changes))


def test_rrf_promotes_agreement_and_ignores_branch_score_scales():
    result = fuse([evidence("A", .99), evidence("B", .01)], [evidence("B", .1), evidence("C", 1.0)], 3)
    assert [e.evidence_id for e in result] == ["B", "A", "C"]
    assert result[0].score == pytest.approx((1 / 62 + 1 / 61) / (2 / 61))
    assert all(0 <= e.score <= 1 for e in result)


def test_duplicates_do_not_inflate_rrf_or_displace_unique_ranks():
    a, b = evidence("A"), evidence("B")
    assert fuse([a, a, b], [b], 3) == fuse([a, b], [b], 3)


def test_empty_branches_and_limit_and_deterministic_ties():
    assert fuse([], [], 3) == []
    assert [e.evidence_id for e in fuse([evidence("B")], [evidence("A")], 1)] == ["A"]
    assert fuse([evidence("A")], [], 1)[0].score == .5


def test_same_evidence_id_with_conflicting_content_is_rejected():
    original = evidence("A")
    for changes in ({"text_excerpt": "Different version"}, {"source_ref": "other"}):
        with pytest.raises(ValueError, match="Conflicting"):
            fuse([original], [original.model_copy(update=changes)], 3)


def test_candidate_pool_is_bounded():
    assert candidate_limit(1) == 10
    assert candidate_limit(10) == 30
    assert candidate_limit(50) == 50


def test_hybrid_preserves_ids_and_dispatches_both_modes():
    calls = []
    def backend(req):
        calls.append(req)
        return RetrievalResult(**req.model_dump(), result=EvidenceResult(evidence=[evidence("A")]))
    req = request()
    result = retrieve_hybrid(req, backend, backend)
    assert result.model_dump(exclude={"result"}) == req.model_dump()
    assert [r.mode for r in calls] == ["vector", "graph"]
    assert all(r.top_k == 10 and r.trace_id == "trace-1" for r in calls)
    assert len(result.result.evidence) == 1
    assert result.result.evidence[0].score == 1.0


@pytest.mark.parametrize("failing_branch", ["vector", "graph"])
def test_dependency_failure_never_returns_silent_partial_success(failing_branch):
    def backend(req):
        if req.mode == failing_branch:
            raise TimeoutError("test dependency outage")
        return RetrievalResult(**req.model_dump(), result=EvidenceResult(evidence=[evidence("A")]))
    with pytest.raises(TimeoutError):
        retrieve_hybrid(request(), backend, backend)


def test_branch_request_identity_mismatch_fails():
    def wrong(req):
        return RetrievalResult(**(req.model_dump() | {"incident_id": "other"}), result=EvidenceResult(evidence=[]))
    with pytest.raises(ValueError, match="identity"):
        retrieve_hybrid(request(), wrong, wrong)


def test_service_routes_hybrid(monkeypatch):
    from rag.service import retrieve
    def backend(req):
        return RetrievalResult(**req.model_dump(), result=EvidenceResult(evidence=[]))
    monkeypatch.setattr("rag.hybrid.retrieve_hybrid", backend)
    assert retrieve(request()).mode == "hybrid"
