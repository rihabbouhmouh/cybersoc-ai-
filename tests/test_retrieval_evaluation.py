import pytest

from evaluation.retrieval import metrics, percentile, evaluate


def test_multiple_relevant_sources_and_duplicate_chunks():
    assert metrics(["other", "T1078", "T1078", "T1021"], ["T1078", "T1021"], 3) == {
        "recall_at_k": 1.0, "reciprocal_rank": .5}
    assert metrics(["T1078"], ["T1078", "T1021"], 1)["recall_at_k"] == .5


def test_empty_retrieval_is_a_miss():
    assert metrics([], ["T1110"], 3) == {"recall_at_k": 0.0, "reciprocal_rank": 0.0}


def test_invalid_metric_labels():
    with pytest.raises(ValueError):
        metrics([], [], 3)


def test_latency_percentiles():
    assert percentile([10, 20, 30], .5) == 20
    assert percentile([10, 20, 30], .95) == 29


def test_no_rag_evaluation_preserves_cases_without_database():
    report = evaluate("no_rag", 3)
    assert len(report["cases"]) == 12
    assert report["corpus_documents"] == 9
    assert report["summary"]["recall_at_k"] == 0
    assert report["summary"]["mrr_at_k"] == 0


def test_database_failures_are_not_reported_as_retrieval_misses(monkeypatch):
    def fail(request):
        raise TimeoutError("test outage")
    monkeypatch.setattr("evaluation.retrieval.retrieve", fail)
    with pytest.raises(TimeoutError):
        evaluate("vector", 3)
