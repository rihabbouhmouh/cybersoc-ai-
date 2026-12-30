"""API v1 tests (Student 4). Run from the repository root:  python -m pytest -q

Before the first run (and after any route or model change):
    python -m backend.export_openapi
"""
import copy
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from _backend_support import NOW, ROOT, app, client, clock, db_kind, empty_engine, store  # noqa: F401
from backend import gate
from backend.app import create_app
from backend.auth import User, get_current_user
from backend.errors import ApiError
from contracts.models import ActionDecision, IncidentStatus

EXAMPLES = ROOT / "contracts" / "examples"
OPENAPI_FILE = ROOT / "contracts" / "openapi.json"


def example(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def new_alert(n: int, **alert_changes) -> dict:
    data = example("alert_event.json")
    data["event_id"] = f"evt-new-{n}"
    data["alert"]["external_id"] = f"wazuh-new-{n}"
    data["alert"].update(alert_changes)
    return data


def error_code(response) -> str:
    return response.json()["error"]["code"]


def shown_hash(client, action_id="act-001") -> str:
    return client.get(f"/api/v1/actions/{action_id}").json()["proposal"]["proposal_hash"]


def decision_body(client, **changes) -> dict:
    body = example("action_decision.json")
    body["proposal_hash"] = shown_hash(client)
    body.update(changes)
    return body


def decide(client, body, action_id="act-001"):
    return client.post(f"/api/v1/actions/{action_id}/decisions", json=body)


# --------------------------------------------------------------------------- #
# Health, correlation id, errors
# --------------------------------------------------------------------------- #
def test_health_and_legacy_routes(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert r.json()["checks"]["database"] == "ok"
    assert r.headers["X-Correlation-ID"].startswith("corr-")
    assert client.get("/health").json() == {"status": "healthy"}
    assert client.get("/").json()["status"] == "running"


def test_safe_correlation_id_is_echoed_and_unsafe_one_replaced(client):
    assert client.get("/api/v1/health", headers={"X-Correlation-ID": "my-corr-1"}).headers["X-Correlation-ID"] == "my-corr-1"
    unsafe = client.get("/api/v1/health", headers={"X-Correlation-ID": "bad id with spaces"})
    assert unsafe.headers["X-Correlation-ID"].startswith("corr-")


def test_unknown_route_and_wrong_method_use_the_error_format(client):
    r = client.get("/api/v1/nothing-here")
    assert r.status_code == 404 and error_code(r) == "NOT_FOUND"
    r = client.delete("/api/v1/health")
    assert r.status_code == 405 and "error" in r.json() and r.headers["X-Correlation-ID"]


def test_unhandled_exception_returns_500_without_details(app):
    @app.get("/boom")
    def boom():
        raise RuntimeError("secret-internal-detail")

    r = TestClient(app, raise_server_exceptions=False).get("/boom")
    assert r.status_code == 500 and error_code(r) == "INTERNAL_ERROR"
    assert "secret-internal-detail" not in r.text
    assert r.headers["X-Correlation-ID"]


# --------------------------------------------------------------------------- #
# Alerts and incidents
# --------------------------------------------------------------------------- #
def test_alert_creates_incident_and_is_idempotent(client):
    first = client.post("/api/v1/alerts", json=new_alert(1))
    assert first.status_code == 202
    ids = first.json()
    again = client.post("/api/v1/alerts", json=new_alert(1))
    assert again.status_code == 202
    assert (again.json()["alert_id"], again.json()["incident_id"]) == (ids["alert_id"], ids["incident_id"])
    incident = client.get(f"/api/v1/incidents/{ids['incident_id']}").json()
    assert incident["status"] == "new" and incident["alert_ids"] == ["evt-new-1"]


def test_invalid_alert_is_422_and_input_is_not_echoed(client):
    r = client.post("/api/v1/alerts", json=new_alert(2, severity="urgent-secret-value"))
    assert r.status_code == 422 and error_code(r) == "VALIDATION_ERROR"
    assert "urgent-secret-value" not in r.text
    assert r.json()["correlation_id"]


def test_incident_list_filters_and_paging(client):
    for n in range(3):
        client.post("/api/v1/alerts", json=new_alert(10 + n))
    page1 = client.get("/api/v1/incidents", params={"limit": 2}).json()
    assert len(page1["items"]) == 2 and page1["next_cursor"]
    page2 = client.get("/api/v1/incidents", params={"limit": 2, "cursor": page1["next_cursor"]}).json()
    assert len(page2["items"]) == 2 and page2["next_cursor"] is None
    seen = {i["incident_id"] for i in page1["items"] + page2["items"]}
    assert len(seen) == 4
    assert len(client.get("/api/v1/incidents", params={"status": "new"}).json()["items"]) == 3
    assert len(client.get("/api/v1/incidents", params={"status": "awaiting_approval"}).json()["items"]) == 1
    assert len(client.get("/api/v1/incidents", params={"severity": "low"}).json()["items"]) == 0


@pytest.mark.parametrize("params", [{"cursor": "abc"}, {"limit": 0}, {"limit": 101}, {"status": "open"}])
def test_incident_list_rejects_bad_parameters(client, params):
    r = client.get("/api/v1/incidents", params=params)
    assert r.status_code == 422 and error_code(r) == "VALIDATION_ERROR"


def test_unknown_incident_is_404(client):
    r = client.get("/api/v1/incidents/inc-missing")
    assert r.status_code == 404 and error_code(r) == "NOT_FOUND"
    assert r.json()["correlation_id"] == r.headers["X-Correlation-ID"]


# --------------------------------------------------------------------------- #
# Investigations and evidence
# --------------------------------------------------------------------------- #
def test_investigation_requires_a_valid_idempotency_key(client):
    assert client.post("/api/v1/incidents/inc-001/investigations").status_code == 422
    r = client.post("/api/v1/incidents/inc-001/investigations", headers={"Idempotency-Key": "short"})
    assert r.status_code == 422 and error_code(r) == "VALIDATION_ERROR"


def test_investigation_flow_is_idempotent_and_creates_a_proposal(client):
    incident_id = client.post("/api/v1/alerts", json=new_alert(20)).json()["incident_id"]
    headers = {"Idempotency-Key": "key-12345678"}
    first = client.post(f"/api/v1/incidents/{incident_id}/investigations", headers=headers,
                        json={"mode": "hybrid_rag"})
    assert first.status_code == 202 and first.json()["status"] == "completed"
    second = client.post(f"/api/v1/incidents/{incident_id}/investigations", headers=headers,
                         json={"mode": "hybrid_rag"})
    assert second.json()["job_id"] == first.json()["job_id"]

    job = client.get(f"/api/v1/investigations/{first.json()['job_id']}").json()
    assert job["status"] == "completed" and job["result"]["classification"] == "suspected_brute_force"
    assert client.get(f"/api/v1/incidents/{incident_id}").json()["status"] == "awaiting_approval"

    evidence = client.get(f"/api/v1/incidents/{incident_id}/evidence").json()["evidence"]
    assert len(evidence) == 1 and evidence[0]["evidence_id"] in job["result"]["evidence_ids"]

    action_id = job["result"]["action_proposal_ids"][0]
    action = client.get(f"/api/v1/actions/{action_id}").json()
    assert action["proposal"]["status"] == "pending_approval"
    assert action["proposal"]["approval_required"] is True
    assert action["proposal"]["proposal_hash"].startswith("sha256:")
    assert action["decision"] is None and action["execution"] is None


def test_investigation_edge_cases(client, store):
    headers = {"Idempotency-Key": "key-12345678"}
    assert client.post("/api/v1/incidents/inc-missing/investigations", headers=headers).status_code == 404
    store.update_incident("inc-001", status=IncidentStatus.closed)
    r = client.post("/api/v1/incidents/inc-001/investigations", headers=headers)
    assert r.status_code == 409 and error_code(r) == "CONFLICT"


def test_viewer_cannot_start_an_investigation(app, client):
    app.dependency_overrides[get_current_user] = lambda: User(id="viewer-01", role="viewer")
    r = client.post("/api/v1/incidents/inc-001/investigations", headers={"Idempotency-Key": "key-12345678"})
    assert r.status_code == 403 and error_code(r) == "FORBIDDEN"


def test_evidence_route_returns_student3_provenance(client, store):
    import hashlib

    from contracts.models import Evidence

    text = "Brute Force technique"
    item = Evidence.model_validate_json(json.dumps({
        "evidence_id": "ev-prov", "source_type": "mitre", "source_ref": "T1110", "text_excerpt": text,
        "score": 0.9, "retrieved_at": "2026-11-12T10:00:00Z",
        "provenance": {
            "source_url": "https://attack.mitre.org/techniques/T1110/",
            "content_kind": "project_authored_summary", "corpus_version": "v1",
            "content_sha256": hashlib.sha256(text.encode()).hexdigest(), "manifest_sha256": "0" * 64,
            "review_status": "development_source_checked", "validation_status": "manifest_matched",
            "reviewed_on": "2026-11-01"},
    }))
    store.add_evidence("inc-001", [item])
    rows = client.get("/api/v1/incidents/inc-001/evidence").json()["evidence"]
    with_prov = [r for r in rows if r["evidence_id"] == "ev-prov"][0]
    assert with_prov["provenance"]["source_url"] == "https://attack.mitre.org/techniques/T1110/"
    assert "provenance" not in [r for r in rows if r["evidence_id"] != "ev-prov"][0]


# --------------------------------------------------------------------------- #
# Incident graph view (best-effort, Student 3's knowledge_graph backend)
# --------------------------------------------------------------------------- #
def test_graph_route_unknown_incident_is_404(client):
    r = client.get("/api/v1/incidents/inc-missing/graph")
    assert r.status_code == 404 and error_code(r) == "NOT_FOUND"


def test_graph_route_degrades_when_the_graph_backend_is_not_installed(client, monkeypatch):
    import sys

    # Simulate a deployment without the heavy graph/vector dependencies installed (the common case
    # for `pip install -r backend/requirements.txt` alone): the route must degrade, not 500.
    monkeypatch.setitem(sys.modules, "knowledge_graph.incident_view", None)
    r = client.get("/api/v1/incidents/inc-001/graph")
    assert r.status_code == 200
    body = r.json()
    assert body == {
        "schema_version": body["schema_version"], "correlation_id": body["correlation_id"],
        "trace_id": None, "incident_id": "inc-001", "available": False, "nodes": [], "edges": [], "truncated": False,
    }


@pytest.mark.parametrize("exception", [
    ValueError("Adapter currently supports the reviewed synthetic incident namespaces only"),
    RuntimeError("Incident graph is not initialized or is stale"),
])
def test_graph_route_degrades_on_a_configuration_or_readiness_error(client, monkeypatch, exception):
    import knowledge_graph.incident_view as incident_view

    def raises(*args, **kwargs):
        raise exception

    monkeypatch.setattr(incident_view, "get_incident_graph", raises)
    r = client.get("/api/v1/incidents/inc-001/graph")
    assert r.status_code == 200
    assert r.json()["available"] is False and r.json()["nodes"] == []


def test_graph_route_degrades_when_neo4j_itself_is_unreachable(client, monkeypatch):
    import knowledge_graph.incident_view as incident_view
    from neo4j.exceptions import ServiceUnavailable

    def raises(*args, **kwargs):
        raise ServiceUnavailable("could not connect")

    monkeypatch.setattr(incident_view, "get_incident_graph", raises)
    r = client.get("/api/v1/incidents/inc-001/graph")
    assert r.status_code == 200 and r.json()["available"] is False


def test_graph_route_returns_nodes_and_edges_when_the_graph_backend_answers(client, monkeypatch):
    import knowledge_graph.incident_view as incident_view
    from knowledge_graph.view_contracts import GraphEdge, GraphNode, IncidentGraphBody, IncidentGraphResult

    alert = GraphNode(id="alert:demo-alert-ssh", type="Alert", label="demo-alert-ssh")
    ip = GraphNode(id="ip:203.0.113.10", type="IP", label="203.0.113.10")
    edge = GraphEdge(id="e1", source="ip:203.0.113.10", target="alert:demo-alert-ssh", type="SOURCE_OF")

    def fake(incident_id, correlation_id, **kwargs):
        return IncidentGraphResult(
            incident_id=incident_id, correlation_id=correlation_id,
            result=IncidentGraphBody(nodes=[ip, alert], edges=[edge], truncated=False),
        )

    monkeypatch.setattr(incident_view, "get_incident_graph", fake)
    body = client.get("/api/v1/incidents/inc-001/graph").json()
    assert body["available"] is True and body["truncated"] is False
    assert {n["id"] for n in body["nodes"]} == {"alert:demo-alert-ssh", "ip:203.0.113.10"}
    assert body["edges"] == [{"id": "e1", "source": "ip:203.0.113.10", "target": "alert:demo-alert-ssh", "type": "SOURCE_OF", "data": {}}]


# (auth itself is covered generically by test_auth.py::test_protected_route_401s_without_a_token --
# this route uses the same Depends(get_current_user) as every other protected route.)


# --------------------------------------------------------------------------- #
# Experiment summary (evaluation/results/)
# --------------------------------------------------------------------------- #
@pytest.fixture
def evaluation_results_dir(tmp_path, monkeypatch):
    import backend.api.v1 as v1

    # A subdirectory of tmp_path, not tmp_path itself: the sqlite "client"/"store" fixtures also
    # write into tmp_path (e.g. test.db), and that file would otherwise show up as a stray "other"
    # result here.
    results_dir = tmp_path / "eval_results"
    results_dir.mkdir()
    monkeypatch.setattr(v1, "EVALUATION_RESULTS_DIR", results_dir)
    return results_dir


def test_list_evaluation_results_is_empty_when_the_directory_is_missing(client, monkeypatch):
    import backend.api.v1 as v1

    monkeypatch.setattr(v1, "EVALUATION_RESULTS_DIR", v1.EVALUATION_RESULTS_DIR / "does-not-exist")
    r = client.get("/api/v1/evaluation/results")
    assert r.status_code == 200 and r.json()["results"] == []


def test_list_evaluation_results_sorts_most_recent_first_and_tags_kind(client, evaluation_results_dir):
    import os
    import time

    old = evaluation_results_dir / "older.json"
    old.write_text("{}", encoding="utf-8")
    new = evaluation_results_dir / "newer.md"
    new.write_text("# report", encoding="utf-8")
    weird = evaluation_results_dir / "notes.txt"
    weird.write_text("plain text", encoding="utf-8")
    # make the mtimes unambiguous regardless of filesystem timestamp resolution
    now = time.time()
    os.utime(old, (now - 60, now - 60))
    os.utime(new, (now, now))
    os.utime(weird, (now - 30, now - 30))

    body = client.get("/api/v1/evaluation/results").json()
    names_in_order = [r["name"] for r in body["results"]]
    assert names_in_order == ["newer.md", "notes.txt", "older.json"]
    by_name = {r["name"]: r for r in body["results"]}
    assert by_name["newer.md"]["kind"] == "md"
    assert by_name["older.json"]["kind"] == "json"
    assert by_name["notes.txt"]["kind"] == "other"
    assert by_name["older.json"]["size_bytes"] == 2


def test_get_evaluation_result_returns_raw_text(client, evaluation_results_dir):
    (evaluation_results_dir / "report.md").write_text("# Title\n\nSome findings.", encoding="utf-8")
    body = client.get("/api/v1/evaluation/results/report.md").json()
    assert body == {
        "schema_version": body["schema_version"], "correlation_id": body["correlation_id"], "trace_id": None,
        "name": "report.md", "kind": "md", "text": "# Title\n\nSome findings.",
    }


def test_get_evaluation_result_unknown_name_is_404(client, evaluation_results_dir):
    r = client.get("/api/v1/evaluation/results/nope.json")
    assert r.status_code == 404 and error_code(r) == "NOT_FOUND"


@pytest.mark.parametrize("name", ["..", "%2e%2e", "..%2fresult.json"])
def test_get_evaluation_result_rejects_path_traversal_attempts(client, evaluation_results_dir, name):
    (evaluation_results_dir.parent / "secret.json").write_text('{"leak": true}', encoding="utf-8")
    r = client.get(f"/api/v1/evaluation/results/{name}")
    assert r.status_code in (404, 422)
    assert "leak" not in r.text


def test_get_evaluation_result_too_large_is_rejected(client, evaluation_results_dir, monkeypatch):
    import backend.api.v1 as v1

    monkeypatch.setattr(v1, "EVALUATION_RESULT_MAX_BYTES", 10)
    (evaluation_results_dir / "big.json").write_text('{"a": "way more than ten bytes"}', encoding="utf-8")
    r = client.get("/api/v1/evaluation/results/big.json")
    assert r.status_code == 422 and error_code(r) == "VALIDATION_ERROR"


# --------------------------------------------------------------------------- #
# Decisions: the security gate
# --------------------------------------------------------------------------- #
def test_approve_uses_server_time_and_updates_state(client, store):
    body = decision_body(client, decided_at="2020-01-01T00:00:00Z")
    r = decide(client, body)
    assert r.status_code == 202
    assert datetime.fromisoformat(r.json()["decided_at"].replace("Z", "+00:00")) == NOW  # client time ignored
    action = client.get("/api/v1/actions/act-001").json()
    # Step 7: approval starts the sandbox execution right away; the test app runs it inline
    # (settings_for_tests), so by the time the response comes back it has already finished.
    assert action["proposal"]["status"] == "succeeded" and action["decision"]["decision_id"] == "dec-001"
    assert action["execution"]["status"] == "succeeded" and action["execution"]["environment"] == "sandbox"
    assert action["execution"]["detail"].startswith("[sandbox]")
    assert client.get("/api/v1/incidents/inc-001").json()["status"] == "resolved"
    assert [a.event_type for a in store.list_audit()].count("action.decision.recorded") == 1
    assert [a.event_type for a in store.list_audit()].count("action.execution.succeeded") == 1


def test_same_decision_replayed_is_safe(client, store):
    body = decision_body(client)
    first, second = decide(client, body), decide(client, body)
    assert first.status_code == second.status_code == 202 and first.json() == second.json()
    assert [a.event_type for a in store.list_audit()].count("action.decision.recorded") == 1


def test_same_decision_id_with_other_content_is_a_conflict(client):
    decide(client, decision_body(client))
    r = decide(client, decision_body(client, comment="changed my mind"))
    assert r.status_code == 409 and error_code(r) == "CONFLICT"


def test_second_decision_on_same_action_is_refused(client):
    decide(client, decision_body(client))
    r = decide(client, decision_body(client, decision_id="dec-002", decision="rejected"))
    assert r.status_code == 409 and error_code(r) == "ACTION_ALREADY_DECIDED"
    # Step 7: the first approval already ran to completion inline by this point.
    assert client.get("/api/v1/actions/act-001").json()["proposal"]["status"] == "succeeded"


def test_wrong_hash_is_refused_and_audited(client, store):
    r = decide(client, decision_body(client, proposal_hash="sha256:" + "0" * 64))
    assert r.status_code == 409 and error_code(r) == "ACTION_HASH_MISMATCH"
    assert client.get("/api/v1/actions/act-001").json()["proposal"]["status"] == "pending_approval"
    refused = [a for a in store.list_audit() if a.event_type == "action.decision.refused"]
    assert refused and refused[-1].details["reason"] == "ACTION_HASH_MISMATCH"


def test_expired_action_is_refused_and_marked_expired(client, clock):
    body = decision_body(client)
    clock["now"] = NOW + timedelta(hours=2)
    r = decide(client, body)
    assert r.status_code == 409 and error_code(r) == "ACTION_EXPIRED"
    assert client.get("/api/v1/actions/act-001").json()["proposal"]["status"] == "expired"


def test_cannot_decide_in_someone_elses_name(client, store):
    r = decide(client, decision_body(client, approved_by="admin-99"))
    assert r.status_code == 403 and error_code(r) == "FORBIDDEN"
    assert client.get("/api/v1/actions/act-001").json()["proposal"]["status"] == "pending_approval"
    assert any(a.event_type == "action.decision.refused" for a in store.list_audit())


def test_viewer_cannot_decide(app, client):
    body = decision_body(client)
    app.dependency_overrides[get_current_user] = lambda: User(id="analyst-01", role="viewer")
    r = decide(client, body)
    assert r.status_code == 403 and error_code(r) == "FORBIDDEN"


def test_unknown_action_and_path_body_mismatch(client):
    assert decide(client, decision_body(client), action_id="act-999").status_code == 404
    r = decide(client, decision_body(client, action_id="act-002"))
    assert r.status_code == 422 and error_code(r) == "VALIDATION_ERROR"


def test_reject_returns_200_and_does_not_start_a_response(client):
    r = decide(client, decision_body(client, decision="rejected", comment="false positive"))
    assert r.status_code == 200
    assert client.get("/api/v1/actions/act-001").json()["proposal"]["status"] == "rejected"
    assert client.get("/api/v1/incidents/inc-001").json()["status"] == "awaiting_approval"


def test_concurrent_decisions_only_one_wins(store, client):
    base = decision_body(client)

    def attempt(n: int) -> str:
        body = copy.deepcopy(base) | {"decision_id": f"dec-race-{n}"}
        try:
            gate.decide(store, "act-001", ActionDecision.model_validate(body),
                        User(id="analyst-01", role="analyst"), "corr-race")
            return "ok"
        except ApiError as exc:
            return exc.code.value

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(attempt, range(10)))
    assert results.count("ok") == 1
    assert results.count("ACTION_ALREADY_DECIDED") == 9


# --------------------------------------------------------------------------- #
# OpenAPI
# --------------------------------------------------------------------------- #
def test_openapi_has_the_twenty_three_routes_event_schemas_and_one_error_format(app):
    spec = app.openapi()
    # 12 + POST /investigations/{job_id}/review (needs_review, 2026-12-07)
    # + POST /auth/login + GET /auth/me (Step 8 authentication, 2026-12-13)
    # + GET /incidents/{id}/graph (incident knowledge-graph view, 2026-12-15)
    # + GET /evaluation/results + GET /evaluation/results/{name} (experiment summary, 2026-12-16)
    # + POST /chat (optional read-only SOC assistant)
    # + GET /statistics/overview (read-only dashboard analytics)
    # + GET /notifications + POST /notifications/read (personal inbox)
    assert len(spec["paths"]) == 23
    for name in ("WsEvent", "AgentStepPayload", "WsClientMessage", "WsControl"):
        assert name in spec["components"]["schemas"]
    assert "HTTPValidationError" not in spec["components"]["schemas"]
    assert "ErrorResponse" in spec["components"]["schemas"]


def test_openapi_file_is_up_to_date(app):
    assert OPENAPI_FILE.exists(), "missing contracts/openapi.json: run python -m backend.export_openapi"
    assert json.loads(OPENAPI_FILE.read_text(encoding="utf-8")) == json.loads(json.dumps(app.openapi())), (
        "contracts/openapi.json is stale: run python -m backend.export_openapi"
    )


# --------------------------------------------------------------------------- #
# Starting the app on different databases
# --------------------------------------------------------------------------- #
def test_default_app_uses_an_in_memory_database_with_demo_data(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite://")
    monkeypatch.setenv("SEED_DEMO", "true")  # explicit: a developer's backend/.env must not change this test
    application = create_app()
    # Built directly (not through the app/client fixtures), so it needs its own override, exactly
    # like the pre-Step-8 DEV_USER behaved: this test is about the database, not about auth.
    application.dependency_overrides[get_current_user] = lambda: User(id="analyst-01", role="analyst")
    with TestClient(application) as client:
        r = client.get("/api/v1/incidents/inc-001")
        assert r.status_code == 200
        assert client.get("/api/v1/health").json()["checks"]["database"] == "ok"


def test_app_refuses_to_start_on_a_database_that_is_not_migrated(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'empty.db').as_posix()}")
    with pytest.raises(RuntimeError, match="alembic"):
        create_app()


def test_health_says_degraded_when_the_database_is_gone(app, client, store):
    store.engine.dispose()
    store.ping = lambda: False  # simulate a lost connection without touching the engine
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "degraded"
    assert r.json()["checks"]["database"] == "unreachable"
