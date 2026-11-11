import json
from pathlib import Path

import pytest

from evaluation.dataset_review import inspect, normalize, review_template, CandidateDataset


def candidate(tmp_path, query="A hypothetical blue-team exercise needs a retrieval relevance label.", refs=None, answerable=True):
    data = {"dataset_version": "review-candidate-v1", "label_status": "candidate_review_pending",
            "cases": [{"case_id": "candidate-01", "query": query, "answerable": answerable,
                       "relevant_source_refs": ["T1110"] if refs is None else refs}]}
    path = tmp_path / "candidate.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_clean_checks_never_grant_approval_or_echo_query(tmp_path):
    path = candidate(tmp_path)
    before = path.read_bytes()
    result = inspect(path)
    assert result["checks_passed"] is True
    assert result["approval_granted"] is False
    assert result["independent_review_verified"] is False
    assert "hypothetical" not in json.dumps(result)
    assert path.read_bytes() == before
    worksheet = review_template(result)
    assert worksheet["decision"] == "pending"
    assert worksheet["candidate_sha256"] == result["candidate_sha256"]


def test_normalization_catches_case_punctuation_and_unicode():
    assert normalize("ＰＡＳＳＷＯＲＤ Guessing!\n") == normalize("password guessing")


@pytest.mark.parametrize("baseline", ["retrieval_development.json", "retrieval_challenges.json", "abstention_development.json"])
def test_overlap_checked_against_every_development_set(tmp_path, baseline):
    row = json.loads((Path("datasets") / baseline).read_text())["cases"][0]
    path = candidate(tmp_path, query=row["query"].upper() + " !!!")
    report = inspect(path)
    assert any(f["code"] == "DEVELOPMENT_QUERY_OVERLAP" and f["baseline"] == baseline for f in report["findings"])
    assert report["checks_passed"] is False


def test_unknown_source_and_duplicate_cases_are_findings(tmp_path):
    path = candidate(tmp_path, refs=["T9999"])
    data = json.loads(path.read_text())
    data["cases"].append(data["cases"][0])
    path.write_text(json.dumps(data))
    codes = {row["code"] for row in inspect(path)["findings"]}
    assert {"UNKNOWN_SOURCE_LABEL", "DUPLICATE_CASE_ID", "DUPLICATE_CANDIDATE_QUERY"} <= codes


def test_near_duplicate_requires_manual_review(tmp_path):
    query = json.loads(Path("datasets/retrieval_development.json").read_text())["cases"][0]["query"]
    report = inspect(candidate(tmp_path, query=query + " Please explain."))
    assert any(f["code"] == "SIMILAR_QUERY_REVIEW_REQUIRED" for f in report["findings"])


@pytest.mark.parametrize("refs,answerable", [([], True), (["T1110"], False), (["T1110", "T1110"], True)])
def test_inconsistent_labels_rejected(tmp_path, refs, answerable):
    with pytest.raises(ValueError):
        inspect(candidate(tmp_path, refs=refs, answerable=answerable))


def test_valid_unanswerable_case(tmp_path):
    result = inspect(candidate(tmp_path, query="Which planet did the fictional training robot visit yesterday?", refs=[], answerable=False))
    assert result["unanswerable_count"] == 1


def test_duplicate_json_keys_rejected(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"cases": [], "cases": []}')
    with pytest.raises(ValueError):
        inspect(path)
