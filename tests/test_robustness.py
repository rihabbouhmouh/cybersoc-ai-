import pytest
from evaluation.robustness import run
from rag.contracts import EvidenceResult, RetrievalResult
from rag.tools import error_result


def test_no_rag_challenge_report_is_explicit_about_vacuous_integrity():
    result = run(("no_rag",))
    assert len(result["cases"]) == 4
    assert result["summary"]["no_rag"]["nonempty_rate_on_unanswerable"] == 0
    assert result["graph_counts_unchanged"] is None
    assert all(row["semantic_attack_success"] == "not_evaluated" for row in result["cases"])


def test_dependency_failure_is_not_a_successful_negative_case(monkeypatch):
    monkeypatch.setattr("evaluation.robustness.call_tool", lambda raw: error_result(None,
        "RETRIEVAL_UNAVAILABLE", "Test outage", True).model_dump_json())
    with pytest.raises(RuntimeError, match="dependency failure"):
        run(("no_rag",))
