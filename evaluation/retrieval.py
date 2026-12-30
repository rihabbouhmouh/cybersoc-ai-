"""Reproducible development retrieval evaluation; no LLM quality claims."""
import hashlib
import json
import math
import platform
from datetime import datetime, timezone
from importlib.metadata import version
from time import perf_counter
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from rag.contracts import RetrievalRequest
from rag.service import retrieve
from rag.vector import ROOT, MODEL, INDEX_VERSION, load_seed
from rag.hybrid import RRF_CONSTANT, candidate_limit
from rag.manifest import load_manifest, manifest_digest
from rag.model_lock import lock_digest


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    case_id: str = Field(min_length=1)
    query: str = Field(min_length=1, max_length=8000)
    relevant_source_refs: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_refs(self):
        if len(self.relevant_source_refs) != len(set(self.relevant_source_refs)):
            raise ValueError("Duplicate relevance labels")
        return self


class Dataset(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    dataset_version: str
    split: Literal["development"]
    cases: list[Case] = Field(min_length=1, max_length=1000)


def metrics(refs, relevant, k):
    # Source-level evaluation: multiple chunks from one source do not count twice.
    ranked = list(dict.fromkeys(refs))[:k]
    relevant = set(relevant)
    if not relevant or k < 1:
        raise ValueError("Nonempty relevance labels and positive k required")
    rank = next((i for i, ref in enumerate(ranked, 1) if ref in relevant), None)
    return {"recall_at_k": len(set(ranked) & relevant) / len(relevant),
            "reciprocal_rank": 1 / rank if rank else 0.0}


def percentile(values, fraction):
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lo, hi = math.floor(position), math.ceil(position)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (position - lo)


def evaluate(mode="vector", k=3):
    from rag.corpus_config import require_development_corpus
    require_development_corpus()
    path = ROOT / "datasets/retrieval_development.json"
    dataset = Dataset.model_validate_json(path.read_text(encoding="utf-8"))
    corpus = load_seed()
    known = {doc.source_ref for doc in corpus}
    if len({case.case_id for case in dataset.cases}) != len(dataset.cases):
        raise ValueError("Duplicate case IDs")
    if any(not set(case.relevant_source_refs) <= known for case in dataset.cases):
        raise ValueError("Relevance labels refer to sources outside the corpus")

    correlation_id = str(uuid4())
    def run(case):
        return retrieve(RetrievalRequest(correlation_id=correlation_id,
            request_id=str(uuid4()), incident_id=f"evaluation-{case.case_id}",
            query=case.query, mode=mode, top_k=k))

    # Report warmup separately; do not hide it inside a measured case.
    started = perf_counter()
    run(dataset.cases[0])
    warmup_ms = (perf_counter() - started) * 1000
    rows = []
    for case in dataset.cases:
        started = perf_counter()
        result = run(case)  # Fail explicitly if retrieval fails; never count outages as misses.
        elapsed_ms = (perf_counter() - started) * 1000
        refs = [item.source_ref for item in result.result.evidence]
        rows.append({**case.model_dump(), "retrieved_source_refs": refs,
                     **metrics(refs, case.relevant_source_refs, k),
                     "latency_ms": elapsed_ms})
    return {
        "report_version": "1.0", "created_at": datetime.now(timezone.utc).isoformat(),
        "dataset_version": dataset.dataset_version, "split": dataset.split,
        "dataset_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "corpus_sha256": hashlib.sha256((ROOT / "datasets/knowledge_seed.json").read_bytes()).hexdigest(),
        "corpus_documents": len(corpus), "mode": mode, "k": k,
        "corpus_version": load_manifest().corpus_version,
        "review_manifest_sha256": manifest_digest(load_manifest()),
        "embedding_model": MODEL if mode in ("vector", "hybrid") else None,
        "embedding_lock_sha256": lock_digest() if mode in ("vector", "hybrid") else None,
        "index_version": INDEX_VERSION if mode in ("vector", "hybrid") else None,
        "python": platform.python_version(), "platform": platform.system(),
        "graph_schema_version": "graph-v1" if mode in ("graph", "hybrid") else None,
        "graph_fixture_sha256": hashlib.sha256((ROOT / "datasets/graph_seed.json").read_bytes()).hexdigest() if mode in ("graph", "hybrid") else None,
        "fusion": {"algorithm": "equal_weight_rrf", "constant": RRF_CONSTANT,
                   "candidates_per_branch": candidate_limit(k), "failure_policy": "require_both"} if mode == "hybrid" else None,
        "packages": {name: version(name) for name in (("qdrant-client", "fastembed", "neo4j") if mode == "hybrid" else ("qdrant-client", "fastembed") if mode == "vector" else ("neo4j",) if mode == "graph" else ("qdrant-client",))},
        "warmup_ms": warmup_ms, "cases": rows,
        "summary": {
            "recall_at_k": sum(row["recall_at_k"] for row in rows) / len(rows),
            "mrr_at_k": sum(row["reciprocal_rank"] for row in rows) / len(rows),
            "latency_p50_ms": percentile([row["latency_ms"] for row in rows], .5),
            "latency_p95_ms": percentile([row["latency_ms"] for row in rows], .95),
        },
        "limitations": ["Project-authored development queries and relevance labels; not held out or independently adjudicated.",
                         "One measured pass per case; latency is descriptive, not a load benchmark.",
                         "No LLM answer generation, faithfulness or action correctness measured.",
                         "Embedding artifact/runtime lock recorded where applicable; independent approval and cross-platform determinism are not established.",
                         "Graph mode uses manually curated term anchors; evaluation incident IDs have no seeded relationships."]}
