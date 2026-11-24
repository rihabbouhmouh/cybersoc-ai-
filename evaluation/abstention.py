"""Offline score-threshold study. This module is never used by runtime retrieval."""
import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator
from rag.contracts import RetrievalRequest
from rag.manifest import canonical_hash, load_manifest, manifest_digest
from rag.model_lock import lock_digest
from rag.service import retrieve
from rag.vector import ROOT, load_seed, MODEL, INDEX_VERSION


class StudyCase(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    case_id: str = Field(min_length=1)
    split: Literal["calibration", "validation"]
    query: str = Field(min_length=1, max_length=8000)
    answerable: bool
    relevant_source_refs: list[str]

    @model_validator(mode="after")
    def consistent_labels(self):
        if self.answerable != bool(self.relevant_source_refs):
            raise ValueError("Answerable cases require relevance labels; negative cases must have none")
        if len(set(self.relevant_source_refs)) != len(self.relevant_source_refs):
            raise ValueError("Duplicate relevance labels")
        return self


class StudyDataset(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dataset_version: str
    label_status: Literal["project_authored_development"]
    cases: list[StudyCase] = Field(min_length=4, max_length=100)

    @model_validator(mode="after")
    def no_query_leakage(self):
        ids = [case.case_id for case in self.cases]
        queries = [" ".join(case.query.casefold().split()) for case in self.cases]
        if len(set(ids)) != len(ids) or len(set(queries)) != len(queries):
            raise ValueError("Duplicate IDs or normalized queries across the study")
        for split in ("calibration", "validation"):
            labels = {case.answerable for case in self.cases if case.split == split}
            if labels != {True, False}:
                raise ValueError("Each split must contain both positive and negative cases")
        return self


def evaluate_threshold(rows, threshold):
    if not rows or not math.isfinite(threshold) or threshold < 0:
        raise ValueError("Nonempty rows and finite nonnegative threshold required")
    counts = dict(tp=0, fp=0, tn=0, fn=0)
    relevant_accepted = 0
    for row in rows:
        score = row["max_vector_score"]
        if score is not None and (not math.isfinite(score) or not 0 <= score <= 1):
            raise ValueError("Scores must be normalized finite vector scores")
        accept = score is not None and score >= threshold
        positive = row["answerable"]
        counts["tp" if positive and accept else "fn" if positive else "fp" if accept else "tn"] += 1
        relevant_accepted += int(accept and positive and bool(set(row["relevant_source_refs"]) & set(row["retrieved_source_refs"])))
    positives, negatives = counts["tp"] + counts["fn"], counts["tn"] + counts["fp"]
    if not positives or not negatives:
        raise ValueError("Both classes are required for balanced accuracy")
    accepted = counts["tp"] + counts["fp"]
    return {**counts, "balanced_accuracy": .5 * (counts["tp"] / positives + counts["tn"] / negatives),
        "false_accept_rate": counts["fp"] / negatives, "false_reject_rate": counts["fn"] / positives,
        "acceptance_coverage": accepted / len(rows),
        "accepted_relevant_context_rate": relevant_accepted / accepted if accepted else None}


def select_threshold(calibration):
    if not calibration or any(row["split"] != "calibration" for row in calibration):
        raise ValueError("Selection may use calibration rows only")
    scores = sorted({row["max_vector_score"] for row in calibration if row["max_vector_score"] is not None})
    candidates = sorted({0.0, *scores, *[(a + b) / 2 for a, b in zip(scores, scores[1:])],
                         math.nextafter(max(scores), math.inf) if scores else 1.0})
    grid = [{"threshold": threshold, "metrics": evaluate_threshold(calibration, threshold)} for threshold in candidates]
    best = max(grid, key=lambda row: (row["metrics"]["balanced_accuracy"],
        -row["metrics"]["false_accept_rate"], row["threshold"]))
    return best, grid


def run(progress=None):
    from rag.corpus_config import require_development_corpus
    require_development_corpus()
    path = ROOT / "datasets/abstention_development.json"
    dataset = StudyDataset.model_validate_json(path.read_text(encoding="utf-8"))
    known = {doc.source_ref for doc in load_seed()}
    if any(not set(case.relevant_source_refs) <= known for case in dataset.cases):
        raise ValueError("Relevance labels reference unknown sources")
    initial_manifest = manifest_digest(load_manifest())
    initial_lock = lock_digest()
    correlation_id = str(uuid4())
    def fetch(case):
        started = perf_counter()
        result = retrieve(RetrievalRequest(correlation_id=correlation_id, request_id=str(uuid4()),
            incident_id=f"abstention-{case.case_id}", query=case.query, mode="vector", top_k=3))
        refs = [item.source_ref for item in result.result.evidence]
        row = {**case.model_dump(), "retrieved_source_refs": refs,
            "max_vector_score": max((item.score for item in result.result.evidence), default=None),
            "latency_ms": (perf_counter() - started) * 1000}
        if progress:
            progress(case.case_id)
        return row
    calibration = [fetch(case) for case in dataset.cases if case.split == "calibration"]
    selection, grid = select_threshold(calibration)
    # Deliberately fit before collecting validation observations.
    validation = [fetch(case) for case in dataset.cases if case.split == "validation"]
    if manifest_digest(load_manifest()) != initial_manifest or lock_digest() != initial_lock:
        raise ValueError("Corpus/model lock changed during the study; results were not saved")
    threshold = selection["threshold"]
    return {"study_version": "1.0", "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset_version": dataset.dataset_version, "dataset_sha256": canonical_hash(dataset.model_dump()),
        "review_manifest_sha256": manifest_digest(load_manifest()), "embedding_lock_sha256": lock_digest(),
        "model": MODEL, "index_version": INDEX_VERSION, "feature": "max_normalized_vector_score",
        "mode": "vector", "experimental_selection": selection, "calibration_grid": grid,
        "validation_metrics": evaluate_threshold(validation, threshold),
        "baseline_return_available_context": {"calibration": evaluate_threshold(calibration, 0.0),
                                           "validation": evaluate_threshold(validation, 0.0)},
        "cases": calibration + validation, "runtime_policy_changed": False, "deployment_approved": False,
        "limitations": ["Both splits are project-authored development data, not independently held-out test data.",
            "Threshold maximizes calibration balanced accuracy; ties prefer fewer false accepts then higher threshold.",
            "A nextafter(max_score) candidate represents rejecting all; it may exceed 1 when max_score is exactly 1.",
            "Do not apply this threshold to graph priorities, hybrid RRF scores or other models/corpora/filters.",
            "This is retrieval-context acceptance, not model answer correctness, confidence or semantic faithfulness.",
            "Positive answerability does not guarantee top-3 evidence relevance; accepted_relevant_context_rate reports that separately.",
            "Direct-call latency includes first-query startup and integrity checks; this is not a performance benchmark.",
            "No runtime cutoff is installed or activated. Independent review and broader validation are required."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation/results/abstention_development.json")
    args = parser.parse_args()
    report = run(progress=lambda case_id: print(f"Scored {case_id}", flush=True))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"experimental_selection": report["experimental_selection"],
                      "validation_metrics": report["validation_metrics"], "runtime_policy_changed": False}, indent=2))


if __name__ == "__main__":
    main()
