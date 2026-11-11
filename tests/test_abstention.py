import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from evaluation.abstention import StudyDataset, evaluate_threshold, select_threshold


def row(score, positive, split="calibration", refs=None):
    return {"split": split, "max_vector_score": score, "answerable": positive,
            "relevant_source_refs": ["T1110"] if positive else [],
            "retrieved_source_refs": refs if refs is not None else ["T1110"]}


def test_threshold_fit_and_validation_are_separate():
    chosen, _ = select_threshold([row(.9, True), row(.2, False)])
    assert chosen["metrics"]["balanced_accuracy"] == 1
    result = evaluate_threshold([row(.85, True, "validation"), row(.95, False, "validation")], chosen["threshold"])
    assert result["fn"] == 1 and result["fp"] == 1  # Failure is preserved, not retuned away.


def test_validation_rows_cannot_be_used_for_selection():
    with pytest.raises(ValueError, match="calibration rows only"):
        select_threshold([row(.9, True), row(.2, False, "validation")])


def test_none_scores_abstain_and_undefined_context_precision_is_null():
    result = evaluate_threshold([row(None, True), row(None, False)], .5)
    assert result["acceptance_coverage"] == 0
    assert result["accepted_relevant_context_rate"] is None


def test_answerability_does_not_hide_wrong_retrieval():
    result = evaluate_threshold([row(.9, True, refs=["T1566"]), row(.2, False)], .8)
    assert result["balanced_accuracy"] == 1
    assert result["accepted_relevant_context_rate"] == 0


def test_dataset_blocks_duplicate_queries_and_inconsistent_labels():
    data = json.loads(Path("datasets/abstention_development.json").read_text())
    data["cases"][-1]["query"] = data["cases"][0]["query"].upper()
    with pytest.raises(ValidationError, match="Duplicate"):
        StudyDataset.model_validate(data)


@pytest.mark.parametrize("score", [float("nan"), float("inf"), -0.1, 1.1])
def test_invalid_scores_are_not_calibrated(score):
    with pytest.raises(ValueError):
        evaluate_threshold([row(score, True), row(.2, False)], .5)


def test_runner_fits_before_validation_and_never_leaks_gold_as_filters(monkeypatch):
    from datetime import datetime, timezone
    from rag.contracts import Evidence, EvidenceResult, RetrievalResult
    import evaluation.abstention as study
    dataset = StudyDataset.model_validate_json(Path("datasets/abstention_development.json").read_text())
    calibration_queries = {case.query for case in dataset.cases if case.split == "calibration"}
    calls = []
    def fake(req):
        calls.append(req)
        evidence = Evidence(evidence_id="test", source_type="mitre", source_ref="T1110",
            text_excerpt="Test fixture", score=.9, retrieved_at=datetime.now(timezone.utc))
        return RetrievalResult(**req.model_dump(), result=EvidenceResult(evidence=[evidence]))
    original = study.select_threshold
    def fitting(rows):
        assert len(calls) == len(calibration_queries)
        assert all(req.query in calibration_queries for req in calls)
        return original(rows)
    monkeypatch.setattr(study, "retrieve", fake)
    monkeypatch.setattr(study, "select_threshold", fitting)
    result = study.run()
    assert len(calls) == len(dataset.cases)
    assert all(req.mode == "vector" and req.filters.source_refs is None for req in calls)
    assert result["runtime_policy_changed"] is False and result["deployment_approved"] is False


def test_recorded_study_reproduces_without_retuning():
    report = json.loads(Path("evaluation/results/abstention_development.json").read_text())
    calibration = [row for row in report["cases"] if row["split"] == "calibration"]
    validation = [row for row in report["cases"] if row["split"] == "validation"]
    selected, _ = select_threshold(calibration)
    assert selected == report["experimental_selection"]
    assert evaluate_threshold(validation, selected["threshold"]) == report["validation_metrics"]
    assert report["deployment_approved"] is False
    from evaluation.report import build
    assert "Offline abstention development study (not deployed)" in build()
