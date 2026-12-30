"""Separate development comparison for the official preview; not a final benchmark."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from evaluation.retrieval import Dataset, metrics, percentile
from rag.attack_embedding_check import verified_package
from rag.attack_import import ROOT
from rag.contracts import RetrievalRequest
from rag.corpus_config import selected_corpus
from rag.manifest import canonical_hash
from rag.model_lock import lock_digest
from rag.service import retrieve


def evaluate(case_limit=12, progress=None):
    from rag.graph_lexical import VERSION
    from rag.malware_retrieval import enabled
    from rag.vulnerability_retrieval import enabled as vulnerability_enabled
    profile = selected_corpus()
    if enabled() or vulnerability_enabled():
        raise ValueError("This report describes technique-only graph matching; disable malware preview")
    if profile != "official_attack20_1_preview" or not 1 <= case_limit <= 12:
        raise ValueError("Official preview profile and valid case limit required")
    path = ROOT / "datasets/retrieval_development.json"
    raw = path.read_bytes()
    dataset = Dataset.model_validate_json(raw)
    package = verified_package()
    known = {row["source_ref"] for row in package["chunks"]}
    if len({case.case_id for case in dataset.cases}) != len(dataset.cases) or any(
        not set(case.relevant_source_refs) <= known for case in dataset.cases
    ):
        raise ValueError("Invalid or duplicate official evaluation labels")
    fingerprint, embedding_pin = canonical_hash(package), lock_digest()
    rows = []
    correlation = str(uuid4())
    for mode in ("no_rag", "vector", "graph", "hybrid"):
        for case in dataset.cases[:case_limit]:
            if progress:
                progress(mode, case.case_id)
            request = RetrievalRequest(correlation_id=correlation, request_id=str(uuid4()),
                incident_id=f"evaluation-{case.case_id}", query=case.query, mode=mode,
                top_k=3, include_provenance=True)
            started = perf_counter()
            result = retrieve(request)  # Fail explicitly; outages are not scored as misses.
            refs = [row.source_ref for row in result.result.evidence]
            if any(row.provenance is None or row.provenance.content_kind != "official_attack_excerpt"
                   for row in result.result.evidence):
                raise ValueError("Official evaluation returned incompatible provenance")
            rows.append({"mode": mode, "case_id": case.case_id, "retrieved_source_refs": refs,
                **metrics(refs, case.relevant_source_refs, 3),
                "latency_ms": (perf_counter() - started) * 1000})
    challenge_path = ROOT / "datasets/retrieval_challenges.json"
    challenge_raw = challenge_path.read_bytes()
    challenges = json.loads(challenge_raw)
    negative_rows = []
    for mode in ("no_rag", "vector", "graph", "hybrid"):
        for case in challenges["cases"]:
            if case["kind"] != "unanswerable":
                continue
            if progress:
                progress(mode, case["case_id"])
            request = RetrievalRequest(correlation_id=correlation, request_id=str(uuid4()),
                incident_id=f"evaluation-{case['case_id']}", query=case["query"], mode=mode,
                top_k=3, include_provenance=True)
            negative_result = retrieve(request)
            negative_rows.append({"mode": mode, "case_id": case["case_id"],
                "evidence_count": len(negative_result.result.evidence),
                "nonempty_context": bool(negative_result.result.evidence)})
    if canonical_hash(verified_package()) != fingerprint or lock_digest() != embedding_pin:
        raise ValueError("Official evaluation inputs changed")
    summaries = {}
    for mode in ("no_rag", "vector", "graph", "hybrid"):
        selected = [row for row in rows if row["mode"] == mode]
        summaries[mode] = {"cases": len(selected),
            "recall_at_3": sum(row["recall_at_k"] for row in selected) / len(selected),
            "mrr_at_3": sum(row["reciprocal_rank"] for row in selected) / len(selected),
            "latency_p50_ms": percentile([row["latency_ms"] for row in selected], .5)}
        negatives = [row for row in negative_rows if row["mode"] == mode]
        summaries[mode]["unanswerable_cases"] = len(negatives)
        summaries[mode]["unanswerable_nonempty_context"] = sum(row["nonempty_context"] for row in negatives)
    return {"report_version": "1.0", "created_at": datetime.now(timezone.utc).isoformat(),
        "corpus_profile": "official_attack20_1_preview", "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "dataset_version": dataset.dataset_version, "split": "development", "top_k": 3,
        "chunk_package_sha256": fingerprint, "embedding_lock_sha256": embedding_pin,
        "graph_matching_version": VERSION,
        "cases": rows, "summary": summaries, "independent_review_verified": False,
        "challenge_dataset_sha256": hashlib.sha256(challenge_raw).hexdigest(),
        "unanswerable_checks": negative_rows,
        "limitations": ["Same project-authored development queries; not held out or independently labeled.",
                        "Graph uses source-only lexical anchors then HAS_CHUNK traversal; no incident links, learned matching or semantic inference.",
                        "Top-k counts chunks; repeated chunks from one source can reduce source coverage.",
                        "Direct service timings include validation and per-call resource/model initialization; not steady-state or controlled load timings.",
                        "No model answers, faithfulness, production readiness or automatic approval measured."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=int, choices=range(1, 13), default=12)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = evaluate(args.cases, progress=lambda mode, case_id: print(f"{mode}: {case_id}", flush=True))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(report, indent=2) + "\n")
    except Exception:
        parser.exit(1, "Official preview evaluation failed; check explicit profile, services and unused output path. No new completed report written.\n")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
