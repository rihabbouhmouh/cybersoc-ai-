"""Sequential development timing of the real JSON retrieval tool boundary."""
import argparse
import hashlib
import json
import platform
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from rag.contracts import RetrievalRequest, RetrievalResult
from rag.manifest import load_manifest, manifest_digest
from rag.model_lock import lock_digest
from rag.tools import call_tool, RESULT_ADAPTER
from evaluation.retrieval import Dataset, percentile

ROOT = Path(__file__).resolve().parents[1]
MODES = ("no_rag", "vector", "graph", "hybrid")


def benchmark(mode="no_rag", rounds=3, case_limit=3, top_k=3, deadline_seconds=30):
    from rag.corpus_config import require_development_corpus
    require_development_corpus()
    if mode not in MODES or not 1 <= rounds <= 10 or not 1 <= case_limit <= 12 or not 1 <= top_k <= 50:
        raise ValueError("Invalid benchmark bounds")
    if not .01 <= deadline_seconds <= 120:
        raise ValueError("Invalid tool deadline")
    path = ROOT / "datasets/retrieval_development.json"
    raw = path.read_bytes()
    dataset = Dataset.model_validate_json(raw)
    cases = dataset.cases[:case_limit]
    if len({case.case_id for case in dataset.cases}) != len(dataset.cases):
        raise ValueError("Duplicate case IDs")
    manifest_before = manifest_digest(load_manifest())
    lock_before = lock_digest() if mode in ("vector", "hybrid") else None
    correlation = str(uuid4())

    def measure(case, phase, round_number):
        request = RetrievalRequest(correlation_id=correlation, request_id=str(uuid4()),
            incident_id=f"latency-{case.case_id}", query=case.query, mode=mode, top_k=top_k)
        started = perf_counter()
        result = RESULT_ADAPTER.validate_json(call_tool(request.model_dump_json(),
            deadline_seconds=deadline_seconds))
        elapsed = (perf_counter() - started) * 1000
        success = isinstance(result, RetrievalResult)
        return {"phase": phase, "round": round_number, "case_id": case.case_id,
                "latency_ms": elapsed, "success": success,
                "error_code": None if success else result.error.code,
                "evidence_count": len(result.result.evidence) if success else None}

    # Each call spawns a fresh worker. This first call is not a persistent-model warmup.
    startup = measure(cases[0], "first_call", 0)
    rows = [measure(case, "measured", number)
            for number in range(1, rounds + 1) for case in cases]
    if manifest_digest(load_manifest()) != manifest_before or (
        lock_before is not None and lock_digest() != lock_before
    ):
        raise ValueError("Benchmark inputs changed during run")
    success_times = [row["latency_ms"] for row in rows if row["success"]]
    all_times = [row["latency_ms"] for row in rows]
    return {
        "report_version": "1.0", "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": "sequential_json_tool_development_latency", "mode": mode,
        "python": platform.python_version(), "platform": platform.system(),
        "dataset_version": dataset.dataset_version,
        "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "review_manifest_sha256": manifest_before, "embedding_lock_sha256": lock_before,
        "case_ids": [case.case_id for case in cases], "rounds": rounds,
        "top_k": top_k, "deadline_seconds": deadline_seconds,
        "first_call": startup, "samples": rows,
        "summary": {"attempts": len(rows), "successes": len(success_times),
            "failures": len(rows) - len(success_times),
            "all_outcomes_p50_ms": percentile(all_times, .5),
            "all_outcomes_p95_ms": percentile(all_times, .95),
            "successful_p50_ms": percentile(success_times, .5) if success_times else None,
            "successful_p95_ms": percentile(success_times, .95) if success_times else None},
        "limitations": [
            "Project-authored development cases; not held out or a quality benchmark.",
            "Sequential calls in fixed case order; no concurrency or throughput measurement.",
            "Every call starts a worker: OS/model file caches may warm, but model memory is not shared between calls.",
            "Timing includes worker startup, validation and backend work; it is not model TTFT.",
            "First call excluded from measured percentiles and reported separately, including failure.",
            "Small sample percentiles are descriptive; errors are counted, never treated as successful empty retrieval.",
            "A worker deadline does not guarantee a hard wall-clock bound on OS process creation or cleanup."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=MODES, default="no_rag")
    parser.add_argument("--rounds", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--cases", type=int, choices=range(1, 13), default=3)
    parser.add_argument("--top-k", type=int, choices=range(1, 51), default=3)
    parser.add_argument("--deadline-seconds", type=float, default=30)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = benchmark(args.mode, args.rounds, args.cases, args.top_k, args.deadline_seconds)
    except Exception:
        parser.exit(1, "Benchmark failed; no report written. Check local configuration and inputs.\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2))
    if not report["first_call"]["success"] or report["summary"]["failures"]:
        parser.exit(1, "Benchmark recorded tool failures; inspect the report.\n")


if __name__ == "__main__":
    main()
