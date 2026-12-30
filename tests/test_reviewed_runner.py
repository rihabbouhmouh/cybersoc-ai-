import json

import pytest

from evaluation import reviewed_runner as runner
from rag.contracts import RetrievalRequest, RetrievalResult, EvidenceResult, Evidence
from rag.provenance import build_provenance
from rag.manifest import load_manifest
from rag.vector import load_seed
from rag.tools import error_result
from datetime import datetime, timezone


def packet(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "source_state", lambda config: {"unit_fixture": "not a real source evaluation"})
    data = {"dataset_version": "unit-fixture", "label_status": "candidate_review_pending", "cases": [
        {"case_id": "fixture-positive", "query": "A laboratory account had seventeen rejected credentials from one exercise client in a minute.",
         "answerable": True, "relevant_source_refs": ["T1110"]},
        {"case_id": "fixture-negative", "query": "Which color is a fictional comet in the exercise story?",
         "answerable": False, "relevant_source_refs": []}]}
    candidate = tmp_path / "candidate.json"
    candidate.write_text(json.dumps(data))
    directory = tmp_path / "packet"
    result = runner.freeze(candidate, directory, runner.Configuration(profile="development"))
    review = {"freeze_sha256": result["freeze_sha256"], "decision": "ready_for_evaluation",
              "reviewer_alias": "unit-fixture-only", "reviewed_on": "2026-11-14",
              "labels_checked": True, "split_history_checked": True, "incident_families_checked": True,
              "rationale": "Synthetic test attestation, not a real independent review"}
    review_path = tmp_path / "review.json"
    review_path.write_text(json.dumps(review))
    return directory, review_path


def fake_tool(monkeypatch, fail_mode=None):
    document = next(doc for doc in load_seed() if doc.source_ref == "T1110")
    def call(raw, **kwargs):
        request = RetrievalRequest.model_validate_json(raw)
        assert request.filters.source_refs is None and request.filters.source_types is None
        if request.mode == fail_mode:
            return error_result(request, "RETRIEVAL_UNAVAILABLE", "Fixture outage", True).model_dump_json()
        evidence = [] if request.mode == "no_rag" else [Evidence(evidence_id="fixture-evidence",
            source_type="mitre", source_ref="T1110", text_excerpt=document.text, score=1.,
            retrieved_at=datetime.now(timezone.utc), provenance=build_provenance(document, load_manifest()))]
        return RetrievalResult(**request.model_dump(), result=EvidenceResult(evidence=evidence)).model_dump_json()
    monkeypatch.setattr(runner, "call_tool", call)


def test_separate_positive_negative_metrics_and_honest_review_claim(tmp_path, monkeypatch):
    directory, review = packet(tmp_path, monkeypatch)
    fake_tool(monkeypatch)
    report = runner.evaluate(directory, review)
    assert report["completed_without_errors"] is True
    assert report["independent_review_verified"] is False and report["approval_granted"] is False
    assert report["summary"]["vector"]["recall_at_k"] == 1.
    assert report["summary"]["vector"]["unanswerable_nonempty_context_rate"] == 1.
    assert report["summary"]["no_rag"]["recall_at_k"] == 0.
    assert "laboratory account" not in json.dumps(report)


def test_outages_never_become_misses_or_partial_quality_scores(tmp_path, monkeypatch):
    directory, review = packet(tmp_path, monkeypatch)
    fake_tool(monkeypatch, fail_mode="vector")
    report = runner.evaluate(directory, review)
    assert report["completed_without_errors"] is False
    assert report["summary"]["vector"]["errors"] == 2
    assert report["summary"]["vector"]["recall_at_k"] is None
    assert report["summary"]["vector"]["unanswerable_nonempty_context_rate"] is None


@pytest.mark.parametrize("change", ["candidate", "review_binding", "source", "pending_review"])
def test_changes_and_incomplete_review_block_before_tool_calls(tmp_path, monkeypatch, change):
    directory, review = packet(tmp_path, monkeypatch)
    monkeypatch.setattr(runner, "call_tool", lambda *a, **k: pytest.fail("Unvalidated data reached a tool"))
    if change == "candidate":
        with (directory / "candidate.json").open("a") as stream:
            stream.write(" ")
    elif change == "source":
        monkeypatch.setattr(runner, "source_state", lambda config: {"changed": True})
    else:
        value = json.loads(review.read_text())
        value["freeze_sha256" if change == "review_binding" else "decision"] = "0" * 64 if change == "review_binding" else "pending"
        review.write_text(json.dumps(value))
    with pytest.raises(ValueError):
        runner.evaluate(directory, review)


def test_post_run_source_drift_prevents_report(tmp_path, monkeypatch):
    directory, review = packet(tmp_path, monkeypatch)
    fake_tool(monkeypatch)
    call = runner.call_tool
    def drift(*args, **kwargs):
        output = call(*args, **kwargs)
        monkeypatch.setattr(runner, "source_state", lambda config: {"changed": True})
        return output
    monkeypatch.setattr(runner, "call_tool", drift)
    with pytest.raises(ValueError):
        runner.evaluate(directory, review)
