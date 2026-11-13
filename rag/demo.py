"""Read-only Student 3 demo using the public synthetic incident and offline CVE."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from rag.contracts import RetrievalRequest, RetrievalFilters
from rag.tools import call_tool, RESULT_ADAPTER
from rag.tool_contracts import ToolError
from threat_intel.contracts import EnrichmentRequest, EnrichmentError
from threat_intel.tools import threat_intelligence_tool, RESULT_ADAPTER as INTEL_ADAPTER


def run(progress=None):
    correlation_id = str(uuid4())
    steps = []
    for mode in ("no_rag", "vector", "graph", "hybrid"):
        request = RetrievalRequest(correlation_id=correlation_id, request_id=str(uuid4()),
            incident_id="demo-inc-ssh", query="Repeated failed authentication and password guessing",
            mode=mode, top_k=3, filters=RetrievalFilters(source_types=["mitre"]), include_provenance=True)
        started = perf_counter()
        result = RESULT_ADAPTER.validate_json(call_tool(request.model_dump_json()))
        steps.append({"step": mode, "status": "error" if isinstance(result, ToolError) else "completed",
                      "elapsed_ms": (perf_counter() - started) * 1000,
                      "response": result.model_dump(mode="json", exclude_none=True)})
        if progress:
            progress(steps[-1])
    request = EnrichmentRequest(correlation_id=correlation_id, request_id=str(uuid4()),
        incident_id="demo-inc-ssh", cve_id="CVE-2021-44228", mode="offline")
    started = perf_counter()
    result = INTEL_ADAPTER.validate_json(threat_intelligence_tool(request.model_dump_json()))
    steps.append({"step": "cve_offline", "status": "error" if isinstance(result, EnrichmentError) else "completed",
                  "elapsed_ms": (perf_counter() - started) * 1000,
                  "response": result.model_dump(mode="json", exclude_none=True)})
    if progress:
        progress(steps[-1])
    return {"demo_version": "1.0", "created_at": datetime.now(timezone.utc).isoformat(),
            "completed": all(step["status"] == "completed" for step in steps), "steps": steps,
            "scope": "Public synthetic Student 3 demonstration; not an end-to-end SOC or model-generated investigation",
            "notes": ["The CVE lookup is independent enrichment, not evidence that this SSH incident involves Log4j.",
                      "No service startup, ingestion, approval or response execution is performed.",
                      "Ranking scores are not probabilities; no generated answer or semantic faithfulness is measured."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    def display(step):
        response = step["response"]
        if "error" in response:
            print(f"{step['step']}: {response['error']['code']}", flush=True)
        elif step["step"] == "cve_offline":
            print(f"cve_offline: {response['result']['record']['cve_id']} (authored fixture, not live)", flush=True)
        else:
            refs = [item["source_ref"] for item in response["result"]["evidence"]]
            print(f"{step['step']}: {refs}", flush=True)
    report = run(display)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("CVE lookup is independent enrichment, not a finding about the SSH incident.")
    print("Student 3 demo completed" if report["completed"] else "Student 3 demo has errors")
    raise SystemExit(0 if report["completed"] else 1)


if __name__ == "__main__":
    main()
