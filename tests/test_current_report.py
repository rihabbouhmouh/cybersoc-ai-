import copy

import pytest

from evaluation import current_report


def test_current_report_keeps_limits_and_pending_acceptance_visible():
    text = current_report.build()
    assert "not held-out" in text
    assert "Actual model-answer semantic support remains unmeasured" in text
    assert "| hybrid | 0.9583" in text


@pytest.mark.parametrize("change", ["mixed_source", "stale_summary", "different_queries"])
def test_current_report_rejects_mixed_or_stale_results(monkeypatch, change):
    original = current_report.artifact
    def artifact(name):
        data = copy.deepcopy(original(name))
        if name == "official_graph_lexical_development.json":
            if change == "mixed_source": data["chunk_package_sha256"] = "0" * 64
            elif change == "different_queries": data["dataset_sha256"] = "0" * 64
            else: data["summary"]["graph"]["recall_at_3"] = 1.
        return data
    monkeypatch.setattr(current_report, "artifact", artifact)
    with pytest.raises(ValueError):
        current_report.build()
