import json
from pathlib import Path

import pytest

from evaluation.report import load_comparison, build, MODES


def copy_reports(tmp_path):
    for name in [f"{mode}_development.json" for mode in MODES] + ["comparison_development.json"]:
        (tmp_path / name).write_text(Path("evaluation/results", name).read_text(), encoding="utf-8")


def test_report_loads_consistent_recorded_comparison():
    reports = load_comparison("evaluation/results")
    assert len(reports["hybrid"]["cases"]) == 12
    report = build()
    assert "not an independent held-out benchmark" in report
    assert "no automatic semantic faithfulness score" in report


def test_report_rejects_mixed_experiments(tmp_path):
    copy_reports(tmp_path)
    path = tmp_path / "graph_development.json"
    data = json.loads(path.read_text())
    data["dataset_sha256"] = "other"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="incompatible"):
        load_comparison(tmp_path)


def test_report_rejects_stale_summary(tmp_path):
    copy_reports(tmp_path)
    path = tmp_path / "comparison_development.json"
    data = json.loads(path.read_text())
    data["summaries"]["hybrid"]["mrr_at_k"] = .5
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="stale"):
        load_comparison(tmp_path)


def setup_demo(monkeypatch, fail_vector=False):
    from rag.contracts import RetrievalRequest, RetrievalResult, EvidenceResult, Evidence
    from rag.tools import error_result
    from rag.vector import load_seed
    from rag.provenance import build_provenance
    from rag.manifest import load_manifest
    from datetime import datetime, timezone
    from threat_intel.contracts import EnrichmentRequest
    from threat_intel.service import IntelService
    calls = []
    def retrieval(raw):
        req = RetrievalRequest.model_validate_json(raw)
        calls.append(req)
        if fail_vector and req.mode == "vector":
            return error_result(req, "RETRIEVAL_TIMEOUT", "Test outage", True).model_dump_json()
        items = []
        if req.mode != "no_rag":
            doc = load_seed()[0]
            items = [Evidence(evidence_id="demo-test", source_type=doc.source_type, source_ref=doc.source_ref,
                text_excerpt=doc.text, score=.9, retrieved_at=datetime.now(timezone.utc),
                provenance=build_provenance(doc, load_manifest()))]
        return RetrievalResult(**req.model_dump(), result=EvidenceResult(evidence=items)).model_dump_json()
    def enrichment(raw):
        req = EnrichmentRequest.model_validate_json(raw)
        calls.append(req)
        return IntelService().lookup(req).model_dump_json()
    monkeypatch.setattr("rag.demo.call_tool", retrieval)
    monkeypatch.setattr("rag.demo.threat_intelligence_tool", enrichment)
    return calls


def test_demo_shares_correlation_but_preserves_distinct_request_ids(monkeypatch):
    from rag.demo import run
    calls = setup_demo(monkeypatch)
    result = run()
    assert result["completed"] is True
    assert len(calls) == 5
    assert len({req.correlation_id for req in calls}) == 1
    assert len({req.request_id for req in calls}) == 5
    assert calls[-1].mode == "offline"


def test_demo_marks_dependency_failure_and_continues_independent_checks(monkeypatch):
    from rag.demo import run
    setup_demo(monkeypatch, fail_vector=True)
    result = run()
    assert result["completed"] is False
    assert len(result["steps"]) == 5
    assert result["steps"][1]["response"]["error"]["code"] == "RETRIEVAL_TIMEOUT"
    assert result["steps"][-1]["status"] == "completed"
