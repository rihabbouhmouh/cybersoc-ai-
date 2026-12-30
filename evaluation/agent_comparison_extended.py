"""CyberSOC AI - Student 2 Extended Agent Benchmark.

B01-B07 and B10: Single-Agent vs Multi-Agent.
B08/B09: separate resilience evaluation (not included here).
No SOC security actions are executed by this benchmark.
"""

import argparse
import csv
import json
import os
import statistics
from datetime import datetime, timezone
from pathlib import Path

from evaluation.agent_comparison import (
    CASES as ORIGINAL_CASES,
    evaluate,
    run_single_agent,
    run_multi_agent,
)


def make_case(case_id, expected, title, description, severity, ip):
    return {
        "case_id": case_id,
        "expected_classification": expected,
        "alert": {
            "title": title,
            "description": description,
            "severity": severity,
            "source_ip": ip,
            "target_host_id": "lab-" + case_id,
            "rule_id": "BENCH-" + case_id,
        },
    }


CASES = {
    "B01": ORIGINAL_CASES[0],
    "B02": ORIGINAL_CASES[1],
    "B03": ORIGINAL_CASES[2],
    "B04": make_case(
        "multiple_failed_logins",
        "suspected_brute_force",
        "Multiple failed SSH logins",
        "32 failed SSH logins against five accounts "
        "from one IP in four minutes. No successful login.",
        "high", "192.0.2.60",
    ),
    "B05": make_case(
        "suspicious_powershell",
        "other_suspicious_activity",
        "Suspicious PowerShell process",
        "PowerShell executed with an encoded argument "
        "and an unusual parent process. No SSH failures.",
        "high", "192.0.2.61",
    ),
    "B06": make_case(
        "possible_data_exfiltration",
        "other_suspicious_activity",
        "Unusual outbound data transfer",
        "Large data transfer to an unfamiliar external host. "
        "Data theft has not been confirmed.",
        "high", "192.0.2.62",
    ),
    "B07": make_case(
        "false_positive_low",
        None,
        "Routine maintenance notification",
        "Approved scheduled backup completed normally. "
        "No suspicious activity was observed.",
        "low", "192.0.2.63",
    ),
    "B10": make_case(
        "critical_incident",
        "suspected_brute_force",
        "Critical SSH authentication failures",
        "200 failed SSH logins against administrator accounts "
        "within three minutes. Compromise is not confirmed.",
        "critical", "192.0.2.64",
    ),
}


def _workflow_failed(row):
    """Support new results and older rows that only contain a workflow status."""
    status = str(row.get("status") or "")
    return bool(row.get("workflow_failed")) or status.endswith("_failed")


def _safe_error_codes(value):
    """Keep only known codes; never export raw tool/LLM error messages."""
    allowed = {
        "INVALID_INVESTIGATION_MODE",
        "RETRIEVAL_VALIDATION_FAILED",
        "INVALID_CVE_ID",
        "EXTERNAL_TOOL_ERROR",
    }
    if not isinstance(value, list):
        return []
    return [
        code if code in allowed else "EXTERNAL_TOOL_ERROR"
        for code in value
        if isinstance(code, str)
    ]


def run_benchmark(selected, repetitions, url, timeout):
    rows = []
    for rep in range(1, repetitions + 1):
        for case_id in selected:
            case = CASES[case_id]
            runners = [
                ("single_agent", run_single_agent),
                ("multi_agent", run_multi_agent),
            ]
            if rep % 2 == 0:
                runners.reverse()

            for architecture, runner in runners:
                print(
                    f"Running {case_id} / {architecture} / repetition {rep}",
                    flush=True,
                )
                result = evaluate(
                    case, architecture, runner, url=url, timeout=timeout
                )
                result["scenario"] = case_id
                result["repetition"] = rep

                # B07 evaluates routing/status, not classification accuracy.
                if case_id == "B07":
                    result["classification_correct"] = None

                # Normalize fields even when a baseline or earlier evaluator omits them.
                result["workflow_failed"] = _workflow_failed(result)
                result["workflow_errors"] = _safe_error_codes(
                    result.get("workflow_errors")
                )
                rows.append(result)
                print(
                    f"  Status: {result['status']} | "
                    f"Latency: {result['latency_ms']} ms | "
                    f"Exception: {result['error_type'] or 'none'} | "
                    f"Workflow failed: {result['workflow_failed']}",
                    flush=True,
                )
    return rows


def save_results(rows, output_dir):
    if not rows:
        raise ValueError("Cannot save an empty benchmark result set")

    folder = Path(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    base = folder / f"student2_extended_{stamp}"
    json_path = base.with_suffix(".json")
    csv_path = base.with_suffix(".csv")
    md_path = base.with_suffix(".md")

    # Make old and new records uniform without altering the caller's rows.
    normalized = []
    for row in rows:
        entry = dict(row)
        entry["workflow_failed"] = _workflow_failed(entry)
        entry["workflow_errors"] = _safe_error_codes(
            entry.get("workflow_errors")
        )
        normalized.append(entry)

    json_path.write_text(
        json.dumps(normalized, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # CSV needs a stable column set; encode the list as JSON rather than repr().
    fieldnames = list(dict.fromkeys(
        key for row in normalized for key in row.keys()
    ))
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in normalized:
            entry = dict(row)
            entry["workflow_errors"] = json.dumps(entry["workflow_errors"])
            writer.writerow(entry)

    lines = [
        "# Student 2 - Extended Agent Benchmark",
        "",
        "Synthetic scenarios; labels not expert-reviewed.",
        "",
        "| Case | Agent | Predicted | Correct | Latency (ms) | Status | Exception | Workflow failed | Workflow errors |",
        "|---|---|---|---|---:|---|---|---|---|",
    ]

    for row in normalized:
        correct = row.get("classification_correct")
        label = "N/A" if correct is None else str(correct)
        codes = ", ".join(row["workflow_errors"]) or "-"
        lines.append(
            f"| {row.get('scenario', '-')} "
            f"| {row.get('architecture', '-')} "
            f"| {row.get('classification') or '-'} "
            f"| {label} "
            f"| {row['latency_ms']:.2f} "
            f"| {row.get('status') or '-'} "
            f"| {row.get('error_type') or '-'} "
            f"| {row['workflow_failed']} "
            f"| {codes} |"
        )

    lines.extend(["", "## Summary", ""])
    for architecture in ("single_agent", "multi_agent"):
        subset = [
            row for row in normalized
            if row.get("architecture") == architecture
        ]
        if not subset:
            lines.append(f"- {architecture}: no runs.")
            continue

        scored = [
            row for row in subset
            if row.get("classification_correct") is not None
        ]
        correct = sum(
            row.get("classification_correct") is True
            for row in scored
        )
        without_exception = [
            row for row in subset if not row.get("error_type")
        ]
        successful = [
            row for row in without_exception
            if not row["workflow_failed"]
        ]
        mean_latency = (
            f"{statistics.mean(row['latency_ms'] for row in successful):.2f} ms"
            if successful else "N/A"
        )
        lines.append(
            f"- {architecture}: "
            f"{correct}/{len(scored)} classification matches, "
            f"{len(without_exception)}/{len(subset)} without exception, "
            f"{len(successful)}/{len(subset)} without exception or recorded workflow failure, "
            f"mean latency for those runs: {mean_latency}."
        )

    lines.extend([
        "",
        "## Limitations",
        "",
        "- B07 checks low-severity behavior; its routing correctness is not separately scored.",
        "- B08 and B09 require separate failure-injection tests.",
        "- Single-Agent and Multi-Agent use different prompts and decision structures.",
        "- Execution order, caching, and model warm-up can affect latency.",
        "- A run without exception or recorded workflow failure is not necessarily a correct SOC decision.",
        "- Classification matching is measured separately from workflow completion.",
        "- Results are exploratory, not generalizable accuracy.",
        "- No SOC response action is executed.",
    ])
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\nResults saved:")
    print(csv_path)
    print(json_path)
    print(md_path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--case", choices=list(CASES), default="B04")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--output-dir", default="evaluation/results")
    args = parser.parse_args()

    if args.list:
        for case_id, case in CASES.items():
            print(case_id, "-", case["case_id"])
        print("B08 - RAG failure (separate test)")
        print("B09 - Qwen timeout (separate test)")
        return

    if args.repetitions < 1:
        parser.error("--repetitions must be >= 1")
    if args.timeout <= 0:
        parser.error("--timeout must be > 0")

    selected = list(CASES) if args.all else [args.case]
    url = os.getenv(
        "QWEN_MODEL_URL", "http://127.0.0.1:8080/v1/chat/completions"
    )
    rows = run_benchmark(selected, args.repetitions, url, args.timeout)
    save_results(rows, args.output_dir)


if __name__ == "__main__":
    main()
