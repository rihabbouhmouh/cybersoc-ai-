"""Read-only Student 3 checks; no startup, ingestion, model download or live CVE lookup."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def collect():
    from rag.contracts import RetrievalRequest, RetrievalFilters, RetrievalResult
    from rag.tools import rag_tool
    from rag.vector import load_seed, configured_store
    from rag.model_lock import load_lock, verify_environment, verify_files
    from knowledge_graph.store import configured_graph, load_fixture
    from threat_intel.contracts import EnrichmentRequest, EnrichmentResult
    from threat_intel.tools import threat_intelligence_tool
    rows = []
    def check(name, operation):
        try:
            operation()
            rows.append({"component": name, "status": "passed"})
        except Exception:
            rows.append({"component": name, "status": "failed", "code": "CHECK_FAILED"})
    correlation_id = str(uuid4())
    req = RetrievalRequest(correlation_id=correlation_id, request_id=str(uuid4()),
        incident_id="local-demo", query="password guessing", mode="no_rag", top_k=1,
        filters=RetrievalFilters(source_refs=["T1110"]), include_provenance=True)
    def assert_evidence(result):
        if [item.source_ref for item in result.result.evidence] != ["T1110"]:
            raise ValueError("Unexpected status check evidence")
        if any(item.provenance is None for item in result.result.evidence):
            raise ValueError("Missing status check provenance")
    def model():
        lock = load_lock()
        verify_environment(lock)
        verify_files(lock)
    def no_rag():
        result = RetrievalResult.model_validate_json(rag_tool(req.model_dump_json()))
        if result.result.evidence:
            raise ValueError("No-RAG returned evidence")
    check("reviewed_corpus_and_graph_fixture", lambda: (load_seed(), load_fixture()))
    check("embedding_artifacts_and_runtime", model)
    check("no_rag_tool", no_rag)
    check("vector_retrieval", lambda: assert_evidence(configured_store().retrieve(req.model_copy(update={"mode": "vector", "request_id": str(uuid4())}))))
    check("graph_retrieval", lambda: assert_evidence(configured_graph().retrieve(req.model_copy(update={"mode": "graph", "request_id": str(uuid4())}))))
    check("hybrid_tool", lambda: assert_evidence(RetrievalResult.model_validate_json(
        rag_tool(req.model_copy(update={"mode": "hybrid", "request_id": str(uuid4())}).model_dump_json()))))
    ti = EnrichmentRequest(correlation_id=correlation_id, request_id=str(uuid4()),
        incident_id="local-demo", cve_id="CVE-2021-44228", mode="offline")
    check("offline_cve_tool", lambda: EnrichmentResult.model_validate_json(threat_intelligence_tool(ti.model_dump_json())))
    return {"report_version": "1.0", "checked_at": datetime.now(timezone.utc).isoformat(),
            "ready": all(row["status"] == "passed" for row in rows), "checks": rows,
            "scope": "Local Student 3 smoke checks only; not full SOC platform readiness or production security approval"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = collect()
    text = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")
    raise SystemExit(0 if report["ready"] else 1)


if __name__ == "__main__":
    main()
