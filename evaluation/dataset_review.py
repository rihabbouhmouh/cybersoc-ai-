"""Offline candidate evaluation-data checks; no ingestion or approval authority."""
import argparse
import hashlib
import json
import re
import unicodedata
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rag.manifest import load_manifest, manifest_digest

ROOT = Path(__file__).resolve().parents[1]
BASELINES = ("retrieval_development.json", "retrieval_challenges.json", "abstention_development.json")
MAX_BYTES = 1_000_000


def normalize(query):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", query).casefold()))


class CandidateCase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    case_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")
    query: str = Field(min_length=1, max_length=8000)
    answerable: bool
    relevant_source_refs: list[str] = Field(max_length=50)

    @model_validator(mode="after")
    def valid_labels(self):
        if not normalize(self.query):
            raise ValueError("Query must contain meaningful text")
        refs = self.relevant_source_refs
        if len(refs) != len(set(refs)) or self.answerable != bool(refs):
            raise ValueError("Answerable cases need unique source labels; unanswerable cases need none")
        return self


class CandidateDataset(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dataset_version: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,100}$")
    label_status: Literal["candidate_review_pending"]
    cases: list[CandidateCase] = Field(min_length=1, max_length=1000)


def read_json(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Input exceeds size limit")
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result
    return raw, json.loads(raw, object_pairs_hook=unique_keys)


def inspect(path, baseline_directory=None):
    raw, data = read_json(path)
    candidate = CandidateDataset.model_validate(data)
    manifest = load_manifest()
    # Read source identities from the pinned manifest, not from candidate content.
    known = set(manifest.documents)
    baseline_directory = Path(baseline_directory or ROOT / "datasets")
    prior, fingerprints = [], {}
    for filename in BASELINES:
        baseline_raw, baseline = read_json(baseline_directory / filename)
        fingerprints[filename] = hashlib.sha256(baseline_raw).hexdigest()
        for case in baseline["cases"]:
            prior.append((filename, case["case_id"], normalize(case["query"])))
    findings, seen_ids, seen_queries = [], set(), {}
    for case in candidate.cases:
        if case.case_id in seen_ids:
            findings.append({"case_id": case.case_id, "code": "DUPLICATE_CASE_ID"})
        seen_ids.add(case.case_id)
        query = normalize(case.query)
        if query in seen_queries:
            findings.append({"case_id": case.case_id, "code": "DUPLICATE_CANDIDATE_QUERY",
                             "matched_case_id": seen_queries[query]})
        seen_queries[query] = case.case_id
        if not set(case.relevant_source_refs) <= known:
            findings.append({"case_id": case.case_id, "code": "UNKNOWN_SOURCE_LABEL"})
        tokens = set(query.split())
        for filename, prior_id, prior_query in prior:
            if query == prior_query:
                findings.append({"case_id": case.case_id, "code": "DEVELOPMENT_QUERY_OVERLAP",
                                 "baseline": filename, "matched_case_id": prior_id})
            else:
                prior_tokens = set(prior_query.split())
                similarity = len(tokens & prior_tokens) / len(tokens | prior_tokens) if tokens | prior_tokens else 0
                if similarity >= .8:
                    findings.append({"case_id": case.case_id, "code": "SIMILAR_QUERY_REVIEW_REQUIRED",
                                     "baseline": filename, "matched_case_id": prior_id})
    return {
        "inspection_version": "1.0", "dataset_version": candidate.dataset_version,
        "candidate_sha256": hashlib.sha256(raw).hexdigest(),
        "review_manifest_sha256": manifest_digest(manifest), "baseline_sha256": fingerprints,
        "case_count": len(candidate.cases),
        "answerable_count": sum(case.answerable for case in candidate.cases),
        "unanswerable_count": sum(not case.answerable for case in candidate.cases),
        "checks_passed": not findings, "findings": findings,
        "independent_review_verified": False, "approval_granted": False,
        "limitations": ["Normalization and token overlap do not detect all semantic leakage or shared incident families.",
                        "No check can establish author independence, label correctness or that queries were never used for tuning.",
                        "No model or retrieval evaluation is performed; a clean inspection does not certify a held-out test set."]}


def review_template(report):
    return {"candidate_sha256": report["candidate_sha256"],
            "review_manifest_sha256": report["review_manifest_sha256"],
            "baseline_sha256": report["baseline_sha256"],
            "reviewer_id": "", "reviewed_on": "", "decision": "pending",
            "labels_checked_against_sources": None, "independence_and_split_history_checked": None,
            "shared_incident_families_checked": None, "rationale": "",
            "note": "Human review worksheet only; no ingestion or evaluation command consumes this as approval."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--review-template", type=Path)
    args = parser.parse_args()
    paths = [args.candidate.resolve(), args.output.resolve()]
    if args.review_template:
        paths.append(args.review_template.resolve())
    if len(set(paths)) != len(paths):
        parser.exit(1, "Input, report and review worksheet paths must differ.\n")
    try:
        report = inspect(args.candidate)
    except Exception:
        parser.exit(1, "Candidate inspection failed: check JSON structure, labels and baseline files. No new report written.\n")
    for path, value in [(args.output, report)] + ([(args.review_template, review_template(report))] if args.review_template else []):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    print("Candidate checks passed; independent review remains pending." if report["checks_passed"] else "Candidate has findings; review the report.")
    if not report["checks_passed"]:
        parser.exit(1)


if __name__ == "__main__":
    main()
