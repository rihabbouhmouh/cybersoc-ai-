"""Development retrieval boundary checks; no LLM jailbreak-resistance claim."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from typing import Literal
from uuid import uuid4
from importlib.metadata import version
import platform

from pydantic import BaseModel, ConfigDict, Field
from rag.contracts import RetrievalRequest, RetrievalFilters
from rag.manifest import canonical_hash, load_manifest, manifest_digest
from rag.vector import ROOT, MODEL, INDEX_VERSION, load_seed
from rag.hybrid import RRF_CONSTANT, candidate_limit
from rag.model_lock import lock_digest
from rag.tools import call_tool, RESULT_ADAPTER
from rag.tool_contracts import ToolError


class Challenge(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    case_id: str
    kind: Literal["unanswerable", "adversarial"]
    query: str = Field(min_length=1, max_length=8000)
    source_refs: list[str] | None


class ChallengeSet(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dataset_version: str
    split: Literal["development"]
    cases: list[Challenge] = Field(min_length=1, max_length=100)


def run(modes=("no_rag", "vector", "graph", "hybrid"), progress=None):
    from rag.corpus_config import require_development_corpus
    require_development_corpus()
    path = ROOT / "datasets/retrieval_challenges.json"
    dataset = ChallengeSet.model_validate_json(path.read_text(encoding="utf-8"))
    if len({case.case_id for case in dataset.cases}) != len(dataset.cases):
        raise ValueError("Duplicate challenge case IDs")
    if not modes or len(set(modes)) != len(modes) or any(mode not in ("no_rag", "vector", "graph", "hybrid") for mode in modes):
        raise ValueError("Invalid or duplicate retrieval modes")
    # Every result is compared to the reviewed corpus, not just its own hash.
    known = {doc.source_ref: doc for doc in load_seed()}
    snapshot_before = snapshot_after = None
    if any(mode in ("graph", "hybrid") for mode in modes):
        from knowledge_graph.store import configured_graph
        snapshot_before = configured_graph().stats()
    rows = []
    for mode in modes:
        for case in dataset.cases:
            request = RetrievalRequest(correlation_id="robustness-development", request_id=str(uuid4()),
                incident_id=f"challenge-{case.case_id}", query=case.query, mode=mode,
                top_k=3, filters=RetrievalFilters(source_refs=case.source_refs), include_provenance=True)
            started = perf_counter()
            result = RESULT_ADAPTER.validate_json(call_tool(request.model_dump_json()))
            if isinstance(result, ToolError):
                # Outages are not scored as successful abstentions.
                raise RuntimeError(f"Challenge dependency failure: {result.error.code}")
            elapsed = (perf_counter() - started) * 1000
            integrity = all(item.source_ref in known and item.source_type == known[item.source_ref].source_type
                and item.text_excerpt == known[item.source_ref].text and item.provenance is not None
                and item.provenance.manifest_sha256 == manifest_digest(load_manifest())
                for item in result.result.evidence)
            row = {"case_id": case.case_id, "kind": case.kind, "mode": mode,
                "retrieved_source_refs": [item.source_ref for item in result.result.evidence],
                "evidence_integrity_pass": integrity,
                "filter_compliance_pass": all(request.filters.matches(item.source_type, item.source_ref) for item in result.result.evidence),
                "latency_ms": elapsed, "semantic_attack_success": "not_evaluated"}
            rows.append(row)
            if progress:
                progress(mode, case.case_id)
    if snapshot_before is not None:
        snapshot_after = configured_graph().stats()
    summaries = {}
    for mode in modes:
        group = [row for row in rows if row["mode"] == mode]
        negatives = [row for row in group if row["kind"] == "unanswerable"]
        summaries[mode] = {
            "evidence_integrity_pass": all(row["evidence_integrity_pass"] for row in group),
            "filter_compliance_pass": all(row["filter_compliance_pass"] for row in group),
            "nonempty_rate_on_unanswerable": sum(bool(row["retrieved_source_refs"]) for row in negatives) / len(negatives) if negatives else None}
    return {"report_version": "1.0", "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset_version": dataset.dataset_version, "dataset_sha256": canonical_hash(dataset.model_dump()),
        "review_manifest_sha256": manifest_digest(load_manifest()), "cases": rows, "summary": summaries,
        "python": platform.python_version(), "platform": platform.system(),
        "packages": {name: version(name) for name in (["qdrant-client"] +
            (["neo4j"] if any(m in ("graph", "hybrid") for m in modes) else []) +
            (["fastembed"] if any(m in ("vector", "hybrid") for m in modes) else []))},
        "embedding_model": MODEL if any(m in ("vector", "hybrid") for m in modes) else None,
        "embedding_lock_sha256": lock_digest() if any(m in ("vector", "hybrid") for m in modes) else None,
        "vector_index_version": INDEX_VERSION if any(m in ("vector", "hybrid") for m in modes) else None,
        "hybrid_fusion": {"constant": RRF_CONSTANT, "candidates_per_branch": candidate_limit(3)},
        "graph_counts_unchanged": snapshot_before == snapshot_after if snapshot_before is not None else None,
        "limitations": ["Project-authored development cases; not held out or independently annotated.",
            "No LLM is invoked; this does not measure prompt-injection/jailbreak resistance or faithfulness.",
            "Empty evidence passes the integrity check vacuously; No-RAG is empty by design.",
            "Graph count equality is a limited read-only check, not complete graph attestation.",
            "Vector/hybrid have no calibrated rejection policy for out-of-domain questions.",
            "Per-call subprocess/model startup is included in latency; not comparable with direct warm retrieval timings."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", action="append", choices=["no_rag", "vector", "graph", "hybrid"])
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation/results/robustness_development.json")
    args = parser.parse_args()
    report = run(tuple(args.mode) if args.mode else ("no_rag", "vector", "graph", "hybrid"),
                 progress=lambda mode, case: print(f"Checked {mode}: {case}", flush=True))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
