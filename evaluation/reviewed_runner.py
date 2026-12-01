"""Frozen-dataset tool evaluation with supplied, unverified review attestation."""
import argparse
import hashlib
import json
import os
import platform
from urllib.parse import urlsplit
from datetime import date, datetime, timezone
from importlib.metadata import version, PackageNotFoundError
from pathlib import Path
from time import perf_counter
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from evaluation.dataset_review import inspect, read_json, CandidateDataset
from evaluation.retrieval import metrics, percentile
from rag.attack_import import ROOT
from rag.contracts import RetrievalRequest, RetrievalResult
from rag.corpus_config import selected_corpus
from rag.manifest import canonical_hash
from rag.model_lock import lock_digest
from rag.tools import call_tool, RESULT_ADAPTER

MODES = ("no_rag", "vector", "graph", "hybrid")


class Configuration(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    profile: Literal["development", "official_attack20_1_preview"]
    top_k: int = Field(default=3, ge=1, le=50)
    deadline_seconds: float = Field(default=30., ge=.01, le=120, allow_inf_nan=False)


class Attestation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    freeze_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    decision: Literal["ready_for_evaluation"]
    reviewer_alias: str = Field(min_length=1, max_length=100)
    reviewed_on: str
    labels_checked: Literal[True]
    split_history_checked: Literal[True]
    incident_families_checked: Literal[True]
    rationale: str = Field(min_length=1, max_length=2000)

    @field_validator("reviewer_alias", "rationale")
    @classmethod
    def meaningful(cls, value):
        if not value.strip():
            raise ValueError("Review notes cannot be blank")
        return value

    @field_validator("reviewed_on")
    @classmethod
    def valid_date(cls, value):
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError("Review date must use YYYY-MM-DD")
        return value


def source_state(config):
    from rag.malware_retrieval import enabled as malware_enabled
    from rag.vulnerability_retrieval import enabled as vulnerability_enabled
    if selected_corpus() != config.profile or malware_enabled() or vulnerability_enabled():
        raise ValueError("Use the frozen technique-only profile with enrichment switches disabled")
    if config.profile == "development":
        from rag.vector import load_seed
        from knowledge_graph.store import load_fixture
        source = {"documents": canonical_hash([doc.model_dump() for doc in load_seed()]),
                  "graph": canonical_hash(load_fixture().model_dump())}
    else:
        from rag.attack_embedding_check import verified_package
        source = {"official_chunks": canonical_hash(verified_package())}
    code = {str(path.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for folder in ("rag", "knowledge_graph", "evaluation")
            for path in sorted(p for p in (ROOT / folder).iterdir() if p.suffix in (".py", ".cypher"))}
    schemas = {path.name: canonical_hash(json.loads(path.read_bytes())) for path in sorted((ROOT / "contracts/jsonschema").glob("*.json"))}
    packages = {}
    for name in ("pydantic", "qdrant-client", "neo4j", "fastembed", "onnxruntime", "tokenizers", "numpy", "huggingface-hub"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    endpoints = {}
    for key, fallback in (("QDRANT_URL", "http://localhost:6333"), ("NEO4J_URI", "bolt://localhost:7687")):
        parsed = urlsplit(os.getenv(key, fallback))
        endpoints[key] = [parsed.scheme, parsed.hostname, parsed.port, parsed.path]
    endpoints.update({key: os.getenv(key, fallback) for key, fallback in (
        ("QDRANT_VECTOR_COLLECTION", "soc_seed_bge_small_v1"), ("NEO4J_DATABASE", "neo4j"),
        ("NEO4J_RETRIEVAL_NAMESPACE", "student3_graph_demo_v1"))})
    return {"profile": config.profile, "sources": source, "embedding_lock": lock_digest(),
            "backend_selection_sha256": canonical_hash(endpoints),
            "python": platform.python_version(), "platform": platform.system(),
            "code_sha256": code, "schemas_sha256": schemas, "packages": packages}


def freeze(candidate, packet, config):
    raw, data = read_json(candidate)
    dataset = CandidateDataset.model_validate(data)
    inspection = inspect(candidate)
    if inspection["candidate_sha256"] != hashlib.sha256(raw).hexdigest() or not inspection["checks_passed"] or not inspection["answerable_count"] or not inspection["unanswerable_count"]:
        raise ValueError("Candidate needs clean checks and both answerability classes")
    document = {"freeze_version": "1.0", "candidate_sha256": hashlib.sha256(raw).hexdigest(),
        "inspection": inspection, "configuration": config.model_dump(), "source_state": source_state(config)}
    packet = Path(packet)
    packet.mkdir(parents=True, exist_ok=False)
    (packet / "candidate.json").write_bytes(raw)
    (packet / "freeze.json").write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    template = {"freeze_sha256": canonical_hash(document), "decision": "pending", "reviewer_alias": "",
                "reviewed_on": "", "labels_checked": None, "split_history_checked": None,
                "incident_families_checked": None, "rationale": ""}
    (packet / "attestation_template.json").write_text(json.dumps(template, indent=2) + "\n", encoding="utf-8")
    return {"freeze_sha256": canonical_hash(document), "case_count": len(dataset.cases), "approval_granted": False}


def validate_packet(packet, review_path):
    packet = Path(packet)
    _, frozen = read_json(packet / "freeze.json")
    raw, data = read_json(packet / "candidate.json")
    _, review_data = read_json(review_path)
    review = Attestation.model_validate(review_data)
    config = Configuration.model_validate(frozen["configuration"])
    if frozen.get("freeze_version") != "1.0" or review.freeze_sha256 != canonical_hash(frozen) or hashlib.sha256(raw).hexdigest() != frozen["candidate_sha256"]:
        raise ValueError("Candidate, freeze or review binding differs")
    inspection = inspect(packet / "candidate.json")
    if not inspection["checks_passed"] or not inspection["answerable_count"] or not inspection["unanswerable_count"]:
        raise ValueError("Frozen data does not meet evaluation checks")
    if inspection != frozen["inspection"] or source_state(config) != frozen["source_state"]:
        raise ValueError("Evaluation inputs changed after freeze")
    return CandidateDataset.model_validate(data), frozen, config, canonical_hash(review_data)


def evaluate(packet, review_path):
    dataset, frozen, config, review_hash = validate_packet(packet, review_path)
    correlation, rows = str(uuid4()), []
    for mode in MODES:
        for case in dataset.cases:
            # Labels never influence filters, anchors or query text.
            request = RetrievalRequest(correlation_id=correlation, request_id=str(uuid4()),
                incident_id="evaluation-" + case.case_id, query=case.query, mode=mode,
                top_k=config.top_k, include_provenance=True)
            started = perf_counter()
            response = RESULT_ADAPTER.validate_json(call_tool(request.model_dump_json(), deadline_seconds=config.deadline_seconds))
            elapsed = (perf_counter() - started) * 1000
            success = isinstance(response, RetrievalResult)
            if success:
                if response.model_dump(exclude={"result"}) != request.model_dump() or len(response.result.evidence) > config.top_k:
                    raise ValueError("Mismatched tool result")
                if any(row.source_type != "mitre" or row.provenance is None for row in response.result.evidence):
                    raise ValueError("Unexpected evidence scope/provenance")
            elif (response.correlation_id, response.error.details.request_id, response.error.details.incident_id) != (correlation, request.request_id, request.incident_id):
                raise ValueError("Mismatched tool error")
            refs = [row.source_ref for row in response.result.evidence] if success else None
            row = {"case_id": case.case_id, "mode": mode, "answerable": case.answerable,
                   "success": success, "latency_ms": elapsed, "source_refs": refs,
                   "error_code": None if success else response.error.code}
            if success and case.answerable:
                row.update(metrics(refs, case.relevant_source_refs, config.top_k))
            rows.append(row)
    _, final_freeze, _, final_review = validate_packet(packet, review_path)
    if canonical_hash(final_freeze) != canonical_hash(frozen) or final_review != review_hash:
        raise ValueError("Freeze or review changed during run")
    summaries = {}
    for mode in MODES:
        selected = [row for row in rows if row["mode"] == mode]
        positives = [row for row in selected if row["answerable"]]
        negatives = [row for row in selected if not row["answerable"]]
        failed = sum(not row["success"] for row in selected)
        summaries[mode] = {"attempts": len(selected), "errors": failed,
            "answerable_cases": len(positives), "unanswerable_cases": len(negatives),
            "recall_at_k": None if failed else sum(row["recall_at_k"] for row in positives) / len(positives),
            "mrr_at_k": None if failed else sum(row["reciprocal_rank"] for row in positives) / len(positives),
            "unanswerable_nonempty_context_rate": None if failed else sum(bool(row["source_refs"]) for row in negatives) / len(negatives),
            "all_outcomes_latency_p50_ms": percentile([row["latency_ms"] for row in selected], .5),
            "all_outcomes_latency_p95_ms": percentile([row["latency_ms"] for row in selected], .95)}
    return {"report_version": "1.0", "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": "supplied_reviewed_technique_dataset", "freeze_sha256": canonical_hash(frozen),
        "review_sha256": review_hash, "configuration": config.model_dump(), "source_state": frozen["source_state"],
        "cases": rows, "summary": summaries, "completed_without_errors": all(row["success"] for row in rows),
        "reviewer_attestation_supplied": True, "independent_review_verified": False, "approval_granted": False,
        "limitations": ["Supplied review attestation is not authenticated, signed or independently verified.",
                        "No LLM answers or semantic faithfulness measured; nonempty context is not an answerability decision.",
                        "One sequential pass in fixed mode/case order; timings include startup and are not a load benchmark.",
                        "Modes with any tool error have no quality rates; errors are not retrieval misses.",
                        "Checks cannot detect every paraphrase, shared incident family or prior tuning exposure."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freezing = commands.add_parser("freeze")
    freezing.add_argument("--packet", type=Path, required=True)
    freezing.add_argument("--candidate", type=Path, required=True)
    freezing.add_argument("--profile", choices=["development", "official_attack20_1_preview"], default="development")
    freezing.add_argument("--top-k", type=int, default=3)
    freezing.add_argument("--deadline-seconds", type=float, default=30.)
    running = commands.add_parser("run")
    running.add_argument("--packet", type=Path, required=True)
    running.add_argument("--review", type=Path, required=True)
    running.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "freeze":
            result = freeze(args.candidate, args.packet, Configuration(profile=args.profile,
                top_k=args.top_k, deadline_seconds=args.deadline_seconds))
        else:
            if args.output.exists():
                raise ValueError("Review and unused output required")
            result = evaluate(args.packet, args.review)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(json.dumps(result, indent=2) + "\n")
        print("Packet frozen; no approval granted" if args.command == "freeze" else "Evaluation report written; review supplied but independence unverified")
        if args.command == "run" and not result["completed_without_errors"]:
            parser.exit(1, "Tool errors recorded; quality rates suppressed for affected modes.\n")
    except Exception:
        parser.exit(1, "Reviewed evaluation failed: verify frozen inputs, review fields, profile, services and output paths.\n")


if __name__ == "__main__":
    main()
