"""Validate and compare four recorded tool-latency runs without rerunning tools."""
import argparse
import hashlib
import json
import math
from pathlib import Path

from evaluation.retrieval import percentile
from evaluation.tool_latency import MODES

COMMON = ("report_version", "scope", "dataset_version", "dataset_sha256",
          "review_manifest_sha256", "case_ids", "rounds", "top_k",
          "deadline_seconds", "python", "platform")


def validate(report, mode):
    if report["mode"] != mode or report["report_version"] != "1.0" or report["scope"] != "sequential_json_tool_development_latency":
        raise ValueError("Unexpected report identity")
    cases, rounds = report["case_ids"], report["rounds"]
    if not cases or len(cases) > 12 or len(cases) != len(set(cases)) or type(rounds) is not int or not 1 <= rounds <= 10:
        raise ValueError("Invalid sampling plan")
    if type(report["top_k"]) is not int or not 1 <= report["top_k"] <= 50:
        raise ValueError("Invalid top_k")
    deadline = report["deadline_seconds"]
    if type(deadline) not in (int, float) or not math.isfinite(deadline) or not .01 <= deadline <= 120:
        raise ValueError("Invalid deadline")
    rows = report["samples"]
    expected = [(r, c) for r in range(1, rounds + 1) for c in cases]
    if [(s["round"], s["case_id"]) for s in rows] != expected:
        raise ValueError("Missing, duplicate or reordered samples")
    first = report["first_call"]
    if (first["phase"], first["round"], first["case_id"]) != ("first_call", 0, cases[0]):
        raise ValueError("Invalid first call")
    for sample in [first, *rows]:
        elapsed = sample["latency_ms"]
        if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0:
            raise ValueError("Invalid timing")
        if type(sample["success"]) is not bool:
            raise ValueError("Invalid outcome")
        if sample["success"]:
            if sample["error_code"] is not None or type(sample["evidence_count"]) is not int or not 0 <= sample["evidence_count"] <= report["top_k"]:
                raise ValueError("Inconsistent successful sample")
        elif not isinstance(sample["error_code"], str) or not sample["error_code"] or sample["evidence_count"] is not None:
            raise ValueError("Inconsistent failed sample")
    if any(row["phase"] != "measured" for row in rows):
        raise ValueError("Invalid measured phase")
    all_times = [row["latency_ms"] for row in rows]
    successful = [row["latency_ms"] for row in rows if row["success"]]
    summary = {"attempts": len(rows), "successes": len(successful),
               "failures": len(rows) - len(successful),
               "all_outcomes_p50_ms": percentile(all_times, .5),
               "all_outcomes_p95_ms": percentile(all_times, .95),
               "successful_p50_ms": percentile(successful, .5) if successful else None,
               "successful_p95_ms": percentile(successful, .95) if successful else None}
    if report["summary"] != summary:
        raise ValueError("Summary does not match samples")
    return summary


def compare(directory):
    reports, hashes, summaries = {}, {}, {}
    for mode in MODES:
        path = Path(directory) / f"tool_latency_{mode}_smoke.json"
        with path.open("rb") as stream:
            raw = stream.read(1_000_001)
        if len(raw) > 1_000_000:
            raise ValueError("Report exceeds comparison input limit")
        reports[mode] = json.loads(raw)
        hashes[mode] = hashlib.sha256(raw).hexdigest()
        summaries[mode] = validate(reports[mode], mode)
    baseline = reports["no_rag"]
    for report in reports.values():
        if any(report[key] != baseline[key] for key in COMMON):
            raise ValueError("Incompatible benchmark settings or inputs")
    if not reports["vector"]["embedding_lock_sha256"] or reports["vector"]["embedding_lock_sha256"] != reports["hybrid"]["embedding_lock_sha256"]:
        raise ValueError("Incompatible embedding locks")
    return {"comparison_version": "1.0", "settings": {key: baseline[key] for key in COMMON},
            "input_file_sha256": hashes,
            "modes": {mode: {"first_call_success": reports[mode]["first_call"]["success"],
                             "first_call_ms": reports[mode]["first_call"]["latency_ms"],
                             **summaries[mode]} for mode in MODES},
            "limitations": ["Recorded local development runs, not independent quality or throughput results.",
                            "Matching metadata does not establish identical hardware load, dependency versions or cache state.",
                            "No automatic fastest-mode recommendation; failures and first calls remain visible."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path("evaluation/results"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = compare(args.directory)
    except (ValueError, KeyError, TypeError, OSError):
        parser.exit(1, "Comparison rejected: missing, invalid or incompatible latency reports.\n")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Four-mode latency comparison written; inspect failures and limitations before interpreting timings.")


if __name__ == "__main__":
    main()
