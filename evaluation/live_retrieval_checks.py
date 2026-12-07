"""Opt-in real retrieval/runner transport check with synthetic incidents.

Uses existing Qdrant/Neo4j read paths and pinned embeddings. Backend persistence
is temporary SQLite. Classification/confidence are explicit transport fixtures;
no SLM, action execution, HTTP UI or browser WebSocket is tested.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch


def collect(profile="development"):
    if profile not in ("development", "official_attack20_1_preview"):
        raise ValueError("Unknown retrieval profile")
    # Scope these explicit operator settings to this CLI process. Never edit .env.
    settings = dict(CYBERSOC_ENABLE_QWEN="false", RETRIEVAL_CORPUS=profile, OFFICIAL_MALWARE_GRAPH="0",
        OFFICIAL_VULNERABILITY_GRAPH="0", HF_HUB_OFFLINE="1", TI_ENABLE_LIVE="0",
        LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false", CYBERSOC_TOOL_TELEMETRY="0")
    with patch.dict(os.environ, settings):
        return _collect(profile)


def _collect(profile):
    from agents.langgraph_runner import LangGraphRunner
    from backend.db.engine import make_engine
    from backend.db.migrate import upgrade
    from backend.runner import check_outcome
    from backend.store import SqlStore
    from contracts.models import AlertEvent, InvestigationRequest, InvestigationStatus
    from rag.model_lock import load_lock, verify_environment, verify_files, lock_digest
    from rag.manifest import canonical_hash

    lock = load_lock()
    verify_environment(lock)
    verify_files(lock)
    engine = make_engine("sqlite+pysqlite://")
    rows = []
    nonce = uuid4().hex
    try:
        upgrade(engine)
        store = SqlStore(engine)
        # Fixtures satisfy the completed-result schema, not model quality claims.
        runner = LangGraphRunner(metadata_provider=lambda state: ("synthetic_transport_probe", 0.0))
        for mode in ("no_rag", "vector_rag", "graph_rag", "hybrid_rag"):
            evidence_sets = []
            for repeat in (1, 2):
                try:
                    now = datetime.now(timezone.utc)
                    event = AlertEvent.model_validate_json(json.dumps({
                        "correlation_id": "synthetic-transport-" + nonce,
                        "trace_id": "synthetic-trace-" + nonce,
                        "event_id": f"synthetic-event-{nonce}-{mode}-{repeat}", "source": "wazuh",
                        "occurred_at": now.isoformat(), "alert": {
                            "external_id": f"synthetic-external-{nonce}-{mode}-{repeat}",
                            "title": "Repeated failed authentication and password guessing",
                            "summary": "Synthetic SSH authentication transport check.",
                            "severity": "high", "source_ip": "203.0.113.10",
                            "target_host_id": "synthetic-transport-host", "rule_id": "synthetic-probe"}}))
                    _, incident_id, _ = store.add_alert(event)
                    request = InvestigationRequest(correlation_id=event.correlation_id, trace_id=event.trace_id,
                        investigation_id=f"synthetic-investigation-{mode}-{repeat}", incident_id=incident_id,
                        alert_ids=[event.event_id], requested_at=now, mode=mode,
                        model_id="synthetic-transport-no-slm", requested_by="synthetic-transport-probe")
                    steps = []
                    outcome = runner.run(request, [event], now, lambda agent, message: steps.append(agent))
                    if outcome.result.status != InvestigationStatus.completed:
                        raise ValueError("Runner did not complete the synthetic retrieval")
                    checked = check_outcome(outcome, job_id=request.investigation_id, incident_id=incident_id)
                    if checked.result.trace_id != request.trace_id:
                        raise ValueError("Trace did not survive the supplied request boundary")
                    if mode == "no_rag":
                        if checked.evidence:
                            raise ValueError("No-RAG unexpectedly returned evidence")
                    elif not checked.evidence or any(item.provenance is None for item in checked.evidence):
                        raise ValueError("Retrieval evidence/provenance missing")
                    store.add_evidence(incident_id, checked.evidence)
                    store.add_evidence(incident_id, checked.evidence)
                    stored = {item.evidence_id: item.model_dump(mode="json") for item in store.list_evidence(incident_id)}
                    expected = {item.evidence_id: item.model_dump(mode="json") for item in checked.evidence}
                    if stored != expected:
                        raise ValueError("Stored evidence differs from the runner output")
                    evidence_sets.append(set(expected))
                    rows.append({"mode": mode, "repeat": repeat, "status": "passed",
                        "evidence_ids": sorted(expected), "source_refs": [item.source_ref for item in checked.evidence],
                        "evidence_payload_sha256": canonical_hash(expected), "trace_preserved": True,
                        "typed_backend_validation": True, "temporary_sqlite_roundtrip": True,
                        "steps_emitted": steps})
                except Exception as exc:
                    rows.append({"mode": mode, "repeat": repeat, "status": "failed",
                                 "code": "LIVE_TRANSPORT_FAILED", "failure_type": type(exc).__name__})
            if len(evidence_sets) == 2 and evidence_sets[0] != evidence_sets[1]:
                rows.append({"mode": mode, "status": "failed", "code": "SOURCE_IDS_CHANGED_FOR_IDENTICAL_QUERY"})
        return {"report_version": "1.0", "checked_at": datetime.now(timezone.utc).isoformat(),
            "scope": "real runner/tools and temporary SQLite transport, synthetic inputs/metadata only",
            "profile": profile, "embedding_lock_sha256": lock_digest(lock), "checks": rows,
            "all_checks_passed": all(row["status"] == "passed" for row in rows),
            "metadata_provider": {"kind": "synthetic_transport_fixture", "confidence": 0.0,
                                  "classification": "synthetic_transport_probe", "not_a_model_quality_result": True},
            "real_slm_called": False, "security_actions_executed": False,
            "http_ui_websocket_tested": False, "source_approval_granted": False,
            "limitations": [
                "Uses actual canonical IDs generated by temporary SQL intake; source queries are synthetic.",
                "Direct InvestigationRequest supplies trace_id; backend HTTP/create_job trace-origin policy is not certified.",
                "No canonical incident topology is automatically ingested by this retrieval probe.",
                "Two identical queries test source-ID reuse and per-incident persistence, not retrieval relevance or capacity.",
                "The private metadata fixture must never be used as real SLM classification/confidence."]}
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-live", action="store_true", help="Explicitly allow real configured retrieval services")
    parser.add_argument("--profile", choices=("development", "official_attack20_1_preview"), default="development")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.run_live:
        parser.error("Use --run-live to explicitly permit configured retrieval calls")
    if args.output.exists():
        parser.error("Output already exists; choose a new report filename")
    try:
        report = collect(args.profile)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(report, indent=2) + "\n")
    except Exception:
        parser.exit(2, "Live transport setup failed; check declared dependencies, pinned cache and service configuration.\n")
    for item in report["checks"]:
        print(item["mode"] + ": " + item["status"])
    print("Transport check only: no SLM output or source approval measured")
    return 0 if report["all_checks_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
