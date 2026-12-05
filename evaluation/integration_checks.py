"""Offline, synthetic integration probes; never connect to a configured database.

No services, model, .env, API artifacts or response actions are touched. Backend
probes use only temporary in-memory SQLite. The optional agent probe replaces
retrieval tools for its duration and restores them afterwards.
"""
import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import hashlib
import importlib
import inspect
import json
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def row(name, status, code, **details):
    return {"check": name, "status": status, "code": code, **details}


def _load_backend():
    return {name: importlib.import_module("backend." + name) for name in
            ("db.engine", "db.migrate", "store", "runner")}


@contextmanager
def _temporary_store(modules):
    # An explicit URL is essential: never read DATABASE_URL or application settings.
    engine = modules["db.engine"].make_engine("sqlite+pysqlite://")
    try:
        modules["db.migrate"].upgrade(engine)
        yield modules["store"].SqlStore(engine)
    finally:
        engine.dispose()


def _new_incident(store, number):
    from contracts.models import AlertEvent
    event = {
        "schema_version": "1.0", "correlation_id": "synthetic-probe",
        "event_id": f"synthetic-probe-{number}", "source": "wazuh",
        "occurred_at": "2000-01-01T00:00:00Z",
        "alert": {"external_id": f"synthetic-probe-{number}",
                  "title": "Synthetic integration probe", "severity": "high",
                  "source_ip": "203.0.113.10", "target_host_id": "synthetic-host",
                  "rule_id": "synthetic-probe"}}
    return store.add_alert(AlertEvent.model_validate_json(json.dumps(event)))[1]


def _evidence(provenance=False):
    from rag.contracts import Evidence
    text = "Synthetic test evidence: repeated password guessing."
    data = {"evidence_id": "synthetic-shared-source", "source_type": "mitre",
            "source_ref": "T1110", "text_excerpt": text, "score": .5,
            "retrieved_at": "2000-01-01T00:00:00Z"}
    if provenance:
        # Validation fixture only: this grants no review/approval to a real source.
        data["provenance"] = {
            "source_url": "https://attack.mitre.org/techniques/T1110/",
            "content_kind": "project_authored_summary", "corpus_version": "synthetic-probe",
            "content_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "manifest_sha256": "0" * 64, "review_status": "development_source_checked",
            "validation_status": "manifest_matched", "reviewed_on": "2000-01-01"}
    return Evidence.model_validate_json(json.dumps(data))


def _reuse(store):
    from sqlalchemy.exc import IntegrityError
    first, second = _new_incident(store, 1), _new_incident(store, 2)
    evidence = _evidence()
    store.add_evidence(first, [evidence])
    try:
        store.add_evidence(second, [evidence])
    except IntegrityError:
        return row("evidence_across_incidents", "failed", "GLOBAL_EVIDENCE_ID_COLLISION")
    valid = all([item.evidence_id for item in store.list_evidence(incident)] == [evidence.evidence_id]
                for incident in (first, second))
    return row("evidence_across_incidents", "passed" if valid else "failed",
               "EVIDENCE_ASSOCIATIONS_PRESERVED" if valid else "EVIDENCE_ASSOCIATIONS_MISSING")


def _repeat(store):
    from sqlalchemy.exc import IntegrityError
    incident = _new_incident(store, 3)
    evidence = _evidence()
    store.add_evidence(incident, [evidence])
    try:
        store.add_evidence(incident, [evidence])
    except IntegrityError:
        return row("evidence_same_incident", "failed", "EVIDENCE_INSERT_NOT_IDEMPOTENT")
    valid = len(store.list_evidence(incident)) == 1
    return row("evidence_same_incident", "passed" if valid else "failed",
               "EVIDENCE_INSERT_IDEMPOTENT" if valid else "DUPLICATE_EVIDENCE_ROWS")


def _failure(store, modules, status):
    from contracts.models import InvestigationMode, InvestigationStatus
    runner_module = modules["runner"]

    class SyntheticFailure(runner_module.MockRunner):
        def run(self, request, alerts, now, emit=lambda agent, message: None):
            outcome = super().run(request, alerts, now)
            result = outcome.result.model_copy(update={
                "status": InvestigationStatus(status), "action_proposal_ids": [],
                "model_id": "synthetic-probe-no-model"})
            return runner_module.RunOutcome(result=result, evidence=outcome.evidence, proposals=[])

    incident = _new_incident(store, 4)
    runner = SyntheticFailure()
    if hasattr(store, "start_investigation"):
        # Earlier backend interface, retained to diagnose main before integration.
        store.runner = runner
        job = store.start_investigation(incident, "synthetic-probe-key", InvestigationMode.hybrid_rag,
            "synthetic-probe-no-model", "synthetic-user", "synthetic-probe")
    else:
        from backend.jobs import InvestigationService
        service = InvestigationService(store, runner, inline=True)
        try:
            job = service.start(incident, "synthetic-probe-key", InvestigationMode.hybrid_rag,
                "synthetic-probe-no-model", "synthetic-user", "synthetic-probe")
        finally:
            service.shutdown()
    observed = store.get_incident(incident).status.value
    valid = job.status.value == status and observed == "failed"
    return row(status + "_investigation", "passed" if valid else "failed",
               "FAILURE_STATUS_PRESERVED" if valid else "INCORRECT_INCIDENT_TERMINAL_STATUS",
               investigation_status=job.status.value, incident_status=observed)


def _schema(store):
    from backend.app import create_app
    kwargs = {}
    if "settings" in inspect.signature(create_app).parameters:
        from backend.settings import Settings
        from backend.runner import MockRunner
        kwargs = {"settings": Settings(_env_file=None, database_url="sqlite+pysqlite://",
            runner="mock", seed_demo=False, mock_runner_delay=0, max_investigation_workers=1),
            "runner": MockRunner(), "inline_jobs": True}
    app = create_app(store, **kwargs)
    try:
        saved = json.loads((ROOT / "contracts/openapi.json").read_text(encoding="utf-8"))
        generated = json.loads(json.dumps(app.openapi()))
        old, new = saved.get("components", {}).get("schemas", {}), generated.get("components", {}).get("schemas", {})
        different = sorted(name for name in old.keys() | new.keys() if old.get(name) != new.get(name))
        valid = saved == generated
        return row("openapi_consistency", "passed" if valid else "failed",
            "OPENAPI_MATCHES" if valid else "OPENAPI_DRIFT", differing_schemas=different,
            paths_match=saved.get("paths") == generated.get("paths"))
    finally:
        jobs = getattr(app.state, "jobs", None)
        if jobs is not None:
            jobs.shutdown()


def backend_checks():
    probes = [("evidence_across_incidents", lambda store, modules: _reuse(store)),
              ("evidence_same_incident", lambda store, modules: _repeat(store)),
              ("failed_investigation", lambda store, modules: _failure(store, modules, "failed")),
              ("cancelled_investigation", lambda store, modules: _failure(store, modules, "cancelled")),
              ("openapi_consistency", lambda store, modules: _schema(store))]
    try:
        modules = _load_backend()
    except ModuleNotFoundError:
        return [row(name, "blocked", "BACKEND_DEPENDENCIES_UNAVAILABLE") for name, _ in probes]
    except ImportError:
        return [row(name, "failed", "BACKEND_IMPORT_ERROR") for name, _ in probes]
    rows = []
    for name, probe in probes:
        try:
            with _temporary_store(modules) as store:
                rows.append(probe(store, modules))
        except Exception as exc:
            # Exceptions may contain URLs, credentials, or payloads. Never echo them.
            rows.append(row(name, "failed", "PROBE_EXECUTION_ERROR", failure_type=type(exc).__name__))
    return rows


def check_agent(module):
    """Exercise the real agent function with synthetic, patched retrieval only."""
    from rag.contracts import EvidenceResult, RetrievalRequest, RetrievalResult
    calls = []
    fixture = _evidence(provenance=True)

    def synthetic_tool(raw):
        request = RetrievalRequest.model_validate_json(raw)
        calls.append(request)
        evidence = [] if request.mode == "no_rag" else [fixture if request.include_provenance
            else fixture.model_copy(update={"provenance": None})]
        return RetrievalResult(**request.model_dump(), result=EvidenceResult(evidence=evidence)).model_dump_json()

    results = []
    # Patching is scoped and restored even if the agent raises; no actual DB/TI call.
    def unexpected_enrichment(*args, **kwargs):
        raise RuntimeError("Unexpected enrichment path in the synthetic probe")

    with ExitStack() as stack:
        stack.enter_context(patch.object(module, "rag_tool", synthetic_tool))
        stack.enter_context(patch.object(module, "knowledge_graph_tool", synthetic_tool))
        stack.enter_context(patch.object(module, "threat_intelligence_tool", unexpected_enrichment, create=True))
        for public_mode, mode in (("no_rag", "no_rag"), ("vector_rag", "vector"),
                                  ("graph_rag", "graph"), ("hybrid_rag", "hybrid")):
            calls.clear()
            update = module.investigation_agent({"incident_id": "synthetic-incident",
                "correlation_id": "synthetic-probe", "trace_id": "synthetic-trace",
                "severity": "high", "investigation_mode": public_mode,
                "alert": {"title": "Synthetic password guessing"}})
            evidence = update.get("retrieved_evidence")
            request = calls[0] if len(calls) == 1 else None
            metadata_ok = request is not None and request.mode == mode and request.include_provenance and request.trace_id == "synthetic-trace"
            expected = [] if mode == "no_rag" else [fixture.model_dump(mode="json")]
            preserved = evidence == expected and update.get("evidence_ids") == [item["evidence_id"] for item in expected]
            results.append({"mode": public_mode, "request_metadata_preserved": metadata_ok,
                            "full_evidence_preserved": preserved,
                            "status_valid": update.get("status") == "investigated"})
    valid = all(all(item[key] for key in ("request_metadata_preserved", "full_evidence_preserved", "status_valid")) for item in results)
    return row("agent_evidence_handoff", "passed" if valid else "failed",
        "AGENT_HANDOFF_MATCHES" if valid else "AGENT_HANDOFF_INCOMPLETE", modes=results)


def agent_check():
    try:
        module = importlib.import_module("agents.investigation")
    except ModuleNotFoundError:
        return row("agent_evidence_handoff", "blocked", "AGENT_MODULE_OR_DEPENDENCIES_UNAVAILABLE")
    except ImportError:
        return row("agent_evidence_handoff", "failed", "AGENT_IMPORT_ERROR")
    try:
        return check_agent(module)
    except Exception:
        return row("agent_evidence_handoff", "failed", "PROBE_EXECUTION_ERROR")


def collect():
    rows = backend_checks() + [agent_check()]
    files = ("evaluation/integration_checks.py", "rag/contracts.py", "backend/store.py",
             "backend/db/models.py", "backend/runner.py", "agents/investigation.py")
    fingerprints = {name: hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                    for name in files if (ROOT / name).is_file()}
    return {"report_version": "1.0", "checked_at": datetime.now(timezone.utc).isoformat(),
        "scope": "offline synthetic integration contract probes, not live SOC or model evaluation",
        "code_sha256": fingerprints,
        "checks": rows, "counts": {status: sum(item["status"] == status for item in rows)
                                   for status in ("passed", "failed", "blocked")},
        "all_checks_passed": all(item["status"] == "passed" for item in rows),
        "real_database_used": False, "real_retrieval_or_model_called": False,
        "source_approval_granted": False}


def exit_code(report):
    return 1 if report["counts"]["failed"] else 2 if report["counts"]["blocked"] else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New JSON report; existing files are never overwritten")
    args = parser.parse_args()
    if args.output and args.output.exists():
        parser.exit(2, "Report already exists; choose another filename.\n")
    report = collect()
    text = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(text)
    print(text, end="")
    return exit_code(report)


if __name__ == "__main__":
    raise SystemExit(main())
