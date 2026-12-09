"""Local tool checks for embedding truncation prevention; no quality benchmark."""
import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

from rag.contracts import RetrievalRequest, RetrievalFilters, RetrievalResult
from rag.tool_contracts import ToolError
from rag.tools import call_tool, RESULT_ADAPTER


def run():
    previous = os.environ.get("RETRIEVAL_CORPUS")
    rows = []
    try:
        for profile in ("development", "official_attack20_1_preview"):
            os.environ["RETRIEVAL_CORPUS"] = profile
            for mode in ("vector", "hybrid"):
                request = RetrievalRequest(correlation_id="token-guard-check", request_id=str(uuid4()),
                    incident_id="local-demo", query="hello " * 511 + "FIXTURE_PRIVATE_MARKER",
                    mode=mode, top_k=1)
                raw = call_tool(request.model_dump_json())
                response = RESULT_ADAPTER.validate_json(raw)
                if not isinstance(response, ToolError) or response.error.code != "RETRIEVAL_VALIDATION_FAILED" or response.error.retryable:
                    raise ValueError("Overlong embedding query was not rejected as expected")
                if "FIXTURE_PRIVATE_MARKER" in raw or response.error.details.request_id != request.request_id:
                    raise ValueError("Error privacy or identity mismatch")
                rows.append({"profile": profile, "mode": mode, "case": "over_limit",
                             "code": response.error.code, "checks_passed": True})
            request = RetrievalRequest(correlation_id="token-guard-check", request_id=str(uuid4()),
                incident_id="local-demo", query="password guessing", mode="vector", top_k=1,
                filters=RetrievalFilters(source_refs=["T1110"]), include_provenance=True)
            response = RetrievalResult.model_validate_json(call_tool(request.model_dump_json()))
            if not response.result.evidence or response.result.evidence[0].source_ref != "T1110":
                raise ValueError("Ordinary retrieval regressed")
            rows.append({"profile": profile, "mode": "vector", "case": "within_limit",
                         "source_ref": "T1110", "checks_passed": True})
    finally:
        if previous is None:
            os.environ.pop("RETRIEVAL_CORPUS", None)
        else:
            os.environ["RETRIEVAL_CORPUS"] = previous
    return {"report_version": "1.0", "scope": "embedding_token_guard_tool_checks",
            "checks": rows, "all_checks_passed": True,
            "limitations": ["Uses local prepared stores and pinned tokenizer/model; not a quality or performance benchmark.",
                            "Embedding input limits do not enforce the downstream SLM prompt/context budget."]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = run()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(report, indent=2) + "\n")
    except Exception:
        parser.exit(1, "Token-guard checks failed; verify local services and use an unused output path.\n")
    print("Six token-guard tool checks passed; no input text stored in report")


if __name__ == "__main__":
    main()
