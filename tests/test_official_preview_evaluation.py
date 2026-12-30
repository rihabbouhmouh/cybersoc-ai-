import json
from pathlib import Path

import pytest

from evaluation.official_preview import evaluate
from evaluation.retrieval import metrics


def test_official_evaluator_refuses_baseline_profile(monkeypatch):
    monkeypatch.setenv("RETRIEVAL_CORPUS", "development")
    with pytest.raises(ValueError):
        evaluate()


def test_recorded_official_metrics_match_all_case_results():
    report = json.loads(Path("evaluation/results/official_preview_development.json").read_text())
    dataset = json.loads(Path("datasets/retrieval_development.json").read_text())
    labels = {case["case_id"]: case["relevant_source_refs"] for case in dataset["cases"]}
    assert report["corpus_profile"] == "official_attack20_1_preview"
    assert report["independent_review_verified"] is False
    assert len(report["cases"]) == 48
    for mode in ("no_rag", "vector", "graph", "hybrid"):
        rows = [row for row in report["cases"] if row["mode"] == mode]
        assert {row["case_id"] for row in rows} == set(labels)
        assert len(rows) == len(labels)
        expected = [metrics(row["retrieved_source_refs"], labels[row["case_id"]], 3) for row in rows]
        assert report["summary"][mode]["recall_at_3"] == pytest.approx(sum(row["recall_at_k"] for row in expected) / 12)
        assert report["summary"][mode]["mrr_at_3"] == pytest.approx(sum(row["reciprocal_rank"] for row in expected) / 12)
