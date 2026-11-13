import copy
import json
from pathlib import Path

import pytest

from evaluation.tool_latency_comparison import compare, validate


def baseline():
    return json.loads(Path("evaluation/results/tool_latency_no_rag_smoke.json").read_text())


@pytest.mark.parametrize("change", ["summary", "missing", "duplicate", "nan", "negative", "outcome"])
def test_rejects_invalid_samples_and_stale_summary(change):
    report = baseline()
    if change == "summary":
        report["summary"]["failures"] = 999
    elif change == "missing":
        report["samples"].pop()
    elif change == "duplicate":
        report["samples"][1] = copy.deepcopy(report["samples"][0])
    elif change == "nan":
        report["samples"][0]["latency_ms"] = float("nan")
    elif change == "negative":
        report["samples"][0]["latency_ms"] = -1
    else:
        report["samples"][0]["error_code"] = "RETRIEVAL_TIMEOUT"
    with pytest.raises(ValueError):
        validate(report, "no_rag")


def write_reports(directory, changed_mode=None, field=None):
    for mode in ("no_rag", "vector", "graph", "hybrid"):
        report = baseline()
        report["mode"] = mode
        report["embedding_lock_sha256"] = "a" * 64 if mode in ("vector", "hybrid") else None
        if mode == changed_mode:
            report[field] = "different"
        (directory / f"tool_latency_{mode}_smoke.json").write_text(json.dumps(report))


@pytest.mark.parametrize("field", ["dataset_sha256", "review_manifest_sha256", "python", "embedding_lock_sha256"])
def test_rejects_mixed_inputs(tmp_path, field):
    write_reports(tmp_path, "hybrid", field)
    with pytest.raises(ValueError):
        compare(tmp_path)


def test_comparison_keeps_sample_accounting(tmp_path):
    write_reports(tmp_path)
    result = compare(tmp_path)
    assert set(result["modes"]) == {"no_rag", "vector", "graph", "hybrid"}
    assert all(row["attempts"] == 6 for row in result["modes"].values())
    assert len(result["input_file_sha256"]) == 4


def test_first_call_failure_remains_visible_without_changing_measured_summary(tmp_path):
    write_reports(tmp_path)
    path = tmp_path / "tool_latency_graph_smoke.json"
    report = json.loads(path.read_text())
    report["first_call"].update(success=False, error_code="RETRIEVAL_TIMEOUT", evidence_count=None)
    path.write_text(json.dumps(report))
    result = compare(tmp_path)
    assert result["modes"]["graph"]["first_call_success"] is False
    assert result["modes"]["graph"]["failures"] == 0
