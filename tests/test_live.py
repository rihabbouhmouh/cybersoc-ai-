"""Step 6 tests: background investigations, live events, one-use tickets and the WebSocket.

Every test runs on SQLite, and on PostgreSQL too when TEST_DATABASE_URL is set.
"""
import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

# Must come first: it skips this whole module when SQLAlchemy or Alembic are not installed.
from _backend_support import NOW, app, client, clock, db_kind, empty_engine, store, settings_for_tests  # noqa: F401
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from backend import gate  # noqa: E402
from backend.api import ws as ws_module  # noqa: E402
from backend.app import create_app  # noqa: E402
from backend.auth import User, get_current_user  # noqa: E402
from backend.db import models as m  # noqa: E402
from backend.db.engine import make_engine  # noqa: E402
from backend.jobs import InvestigationService  # noqa: E402
from backend.runner import MockRunner  # noqa: E402
from backend.store import SqlStore  # noqa: E402
from contracts.models import ActionDecision, AlertEvent, InvestigationMode  # noqa: E402

ANALYST = User(id="analyst-01", role="analyst")
EXAMPLES = __import__("pathlib").Path(__file__).resolve().parents[1] / "contracts" / "examples"
SEED_EVENTS = 7  # the demo incident inc-001 starts with a history of 7 events


def new_event(n: int) -> AlertEvent:
    data = json.loads((EXAMPLES / "alert_event.json").read_text(encoding="utf-8"))
    data["event_id"] = f"evt-live-{n}"
    data["alert"]["external_id"] = f"ext-live-{n}"
    return AlertEvent.model_validate_json(json.dumps(data))


def new_incident(store: SqlStore, n: int) -> str:
    return store.add_alert(new_event(n))[1]


def wait_for(predicate, timeout: float = 10.0, interval: float = 0.02):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(interval)
    raise AssertionError("condition not reached in time")


def start(service: InvestigationService, incident_id: str, key: str = "key-live-0001"):
    return service.start(incident_id, key, InvestigationMode.hybrid_rag, None, "analyst-01", "corr-live")


def types_of(store: SqlStore, incident_id: str) -> list[str]:
    return [e.type for e in store.list_events(incident_id)]


class FailingRunner:
    def run(self, request, alerts, now, emit=lambda a, b: None):
        raise RuntimeError("secret-internal-detail: password=hunter2")


class SlowRunner:
    """Reports a step, sleeps past the time limit, then reports another step and returns."""

    def __init__(self, seconds: float):
        self.seconds = seconds
        self.finished = threading.Event()

    def run(self, request, alerts, now, emit=lambda a, b: None):
        emit("triage", "first step")
        time.sleep(self.seconds)
        emit("response", "late step that must be ignored")
        try:
            return MockRunner().run(request, alerts, now)
        finally:
            self.finished.set()


class CountingRunner(MockRunner):
    def __init__(self):
        super().__init__()
        self.calls = 0
        self._lock = threading.Lock()

    def run(self, request, alerts, now, emit=lambda a, b: None):
        with self._lock:
            self.calls += 1
        time.sleep(0.2)
        return super().run(request, alerts, now, emit)


# --------------------------------------------------------------------------- #
# Background investigations and their events
# --------------------------------------------------------------------------- #
def test_a_background_job_runs_and_publishes_ordered_events(store):
    incident_id = new_incident(store, 1)
    service = InvestigationService(store, MockRunner())
    try:
        job = start(service, incident_id)
        assert job.status.value == "queued"  # the answer does not wait for the work
        wait_for(lambda: store.get_job(job.job_id).status.value == "completed")
        events = store.list_events(incident_id)
        assert [e.type for e in events] == [
            "investigation.queued", "incident.status_changed", "investigation.started",
            "investigation.agent_step.completed", "investigation.agent_step.completed",
            "investigation.agent_step.completed", "investigation.completed", "incident.status_changed",
        ]
        assert [e.sequence for e in events] == list(range(1, 9))
        assert [e.payload["status"] for e in events if e.type == "incident.status_changed"] == [
            "investigating", "awaiting_approval"]
        assert store.get_incident(incident_id).status.value == "awaiting_approval"
    finally:
        service.shutdown()


def test_event_sequences_stay_unique_and_contiguous_under_concurrency(store):
    incident_id = new_incident(store, 2)

    def emit(_):
        return store.emit(incident_id, "incident.status_changed", {"status": "investigating"}, "corr-c").sequence

    with ThreadPoolExecutor(max_workers=8) as pool:
        sequences = list(pool.map(emit, range(8)))
    assert sorted(sequences) == list(range(1, 9))


def test_an_event_with_a_wrong_type_or_payload_is_refused_and_not_stored(store):
    incident_id = new_incident(store, 3)
    with pytest.raises(ValueError, match="unknown event type"):
        store.emit(incident_id, "investigation.exploded", {}, "corr-x")
    with pytest.raises(ValueError):
        store.emit(incident_id, "investigation.failed", {"investigation_id": "inv-1", "reason": "Traceback ..."}, "corr-x")
    assert store.list_events(incident_id) == []


def test_a_runner_error_fails_the_job_and_never_leaks_its_text(store):
    incident_id = new_incident(store, 4)
    service = InvestigationService(store, FailingRunner())
    try:
        job = start(service, incident_id)
        wait_for(lambda: store.get_job(job.job_id).status.value == "failed")
    finally:
        service.shutdown()
    assert store.get_incident(incident_id).status.value == "failed"
    events = store.list_events(incident_id)
    failed = [e for e in events if e.type == "investigation.failed"]
    assert len(failed) == 1 and failed[0].payload["reason"] == "runner_error"
    everything = json.dumps([e.model_dump(mode="json") for e in events]) + store.get_job(job.job_id).model_dump_json()
    assert "secret-internal-detail" not in everything and "hunter2" not in everything

    # the incident can be investigated again with a new key
    good = InvestigationService(store, MockRunner(), inline=True)
    assert start(good, incident_id, "key-live-0002").status.value == "completed"


def test_a_runner_that_is_too_slow_is_failed_and_its_late_result_is_thrown_away(store):
    incident_id = new_incident(store, 5)
    runner = SlowRunner(seconds=0.8)
    service = InvestigationService(store, runner, timeout_seconds=0.2)
    try:
        job = start(service, incident_id)
        wait_for(lambda: store.get_job(job.job_id).status.value == "failed")
        assert runner.finished.wait(10)  # the abandoned runner finishes in the background...
        time.sleep(0.2)
    finally:
        service.shutdown()
    events = store.list_events(incident_id)
    failed = [e for e in events if e.type == "investigation.failed"]
    assert [e.payload["reason"] for e in failed] == ["timeout"]
    assert store.get_job(job.job_id).status.value == "failed"  # ...and changes nothing
    assert store.list_evidence(incident_id) == []
    steps = [e.payload["message"] for e in events if e.type == "investigation.agent_step.completed"]
    assert steps == ["first step"]  # the late step was ignored


def test_the_same_key_sent_at_once_runs_the_investigation_once(store):
    incident_id = new_incident(store, 6)
    runner = CountingRunner()
    service = InvestigationService(store, runner)
    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs = list(pool.map(lambda _: start(service, incident_id, "key-live-same"), range(8)))
        assert len({j.job_id for j in jobs}) == 1
        wait_for(lambda: store.get_job(jobs[0].job_id).status.value == "completed")
    finally:
        service.shutdown()
    assert runner.calls == 1


def test_jobs_left_over_from_a_previous_run_are_failed_at_start_but_new_ones_are_not(store, clock):
    incident_id = new_incident(store, 7)
    job, request = store.create_job(incident_id, "key-old-0001", InvestigationMode.hybrid_rag, None, "analyst-01", "corr-r")
    store.mark_running(job.job_id, "corr-r")  # "the server stopped here"

    clock["now"] += timedelta(minutes=1)
    restarted = InvestigationService(store, MockRunner(), inline=True)
    newer, _ = store.create_job(new_incident(store, 8), "key-new-0001", InvestigationMode.hybrid_rag, None, "analyst-01", "corr-r")
    assert restarted.recover_interrupted() == 1
    assert store.get_job(job.job_id).status.value == "failed"
    assert store.get_job(newer.job_id).status.value == "queued"  # created after the restart: left alone
    assert store.get_incident(incident_id).status.value == "failed"
    reasons = [e.payload["reason"] for e in store.list_events(incident_id) if e.type == "investigation.failed"]
    assert reasons == ["interrupted"]


def test_the_app_recovers_interrupted_jobs_when_it_starts(store, clock):
    incident_id = new_incident(store, 9)
    job, _ = store.create_job(incident_id, "key-old-0002", InvestigationMode.hybrid_rag, None, "analyst-01", "corr-r")
    clock["now"] += timedelta(minutes=1)
    application = create_app(store, runner=MockRunner(), settings=settings_for_tests())
    application.dependency_overrides[get_current_user] = lambda: User(id="analyst-01", role="analyst")
    with TestClient(application) as client:
        assert client.get(f"/api/v1/investigations/{job.job_id}").json()["status"] == "failed"


def test_deciding_an_action_adds_events_in_the_same_transaction(store):
    before = len(store.list_events("inc-001"))
    proposal = store.get_proposal("act-001")
    decision = ActionDecision.model_validate({
        "schema_version": "1.0", "correlation_id": "corr-d", "decision_id": "dec-live-1", "action_id": "act-001",
        "decision": "approved", "approved_by": "analyst-01", "decided_at": NOW.isoformat(),
        "proposal_hash": proposal.proposal_hash})
    gate.decide(store, "act-001", decision, ANALYST, "corr-d")
    new = store.list_events("inc-001", after_sequence=before)
    assert [e.type for e in new] == ["action.decision.recorded", "incident.status_changed"]
    assert new[0].payload == {"action_id": "act-001", "decision": "approved"}
    assert new[1].payload == {"status": "responding"}


def test_the_event_log_can_only_grow(store):
    with pytest.raises(DBAPIError, match="append-only"):
        with store.engine.begin() as connection:
            connection.exec_driver_sql("UPDATE incident_events SET type = 'x'")
    with pytest.raises(DBAPIError, match="append-only"):
        with store.engine.begin() as connection:
            connection.exec_driver_sql("DELETE FROM incident_events")
    assert len(store.list_events("inc-001")) == SEED_EVENTS


# --------------------------------------------------------------------------- #
# Tickets
# --------------------------------------------------------------------------- #
def test_a_ticket_works_once(store):
    ticket, ttl = store.create_ws_ticket("analyst-01", "analyst")
    assert ttl == 30 and len(ticket) >= 32
    assert store.consume_ws_ticket(ticket) == ("analyst-01", "analyst")
    assert store.consume_ws_ticket(ticket) is None


def test_an_expired_or_unknown_ticket_is_refused(store, clock):
    ticket, _ = store.create_ws_ticket("analyst-01", "analyst")
    clock["now"] += timedelta(seconds=31)
    assert store.consume_ws_ticket(ticket) is None
    for bad in ["", "nope", "x" * 201]:
        assert store.consume_ws_ticket(bad) is None


def test_only_the_hash_of_a_ticket_is_stored_and_old_rows_are_cleaned(store, clock):
    ticket, _ = store.create_ws_ticket("analyst-01", "analyst")
    with store.session() as s:
        hashes = list(s.scalars(select(m.TicketRow.ticket_hash)))
    assert hashes == [hashlib.sha256(ticket.encode()).hexdigest()] and ticket not in hashes
    clock["now"] += timedelta(hours=2)
    store.create_ws_ticket("analyst-01", "analyst")
    with store.session() as s:
        assert s.scalar(select(func.count()).select_from(m.TicketRow)) == 1


# --------------------------------------------------------------------------- #
# Clear messages when the database cannot be used
# --------------------------------------------------------------------------- #
def test_an_unreachable_server_is_explained_without_showing_the_password():
    pytest.importorskip("psycopg")
    engine = make_engine("postgresql+psycopg://soc:s3cretpw@127.0.0.1:1/soc")
    with pytest.raises(RuntimeError) as caught:
        SqlStore(engine).check_schema()
    assert "Cannot reach the database at 127.0.0.1:1" in str(caught.value)
    assert "s3cretpw" not in str(caught.value)
    engine.dispose()


@pytest.mark.parametrize("reason,expected", [
    # the exact text a real PostgreSQL gave on the developer's machine
    ('connection failed: connection to server at "127.0.0.1", port 5432 failed: FATAL:  password authentication failed for user "soc"',
     "refused the password for user 'soc' at 127.0.0.1:5432"),
    ('connection failed: connection to server at "127.0.0.1", port 5432 failed: Connection refused', "Cannot reach the database at 127.0.0.1:5432"),
    ('connection failed: connection to server at "10.0.0.9", port 5432 failed: timeout expired', "Cannot reach the database at 127.0.0.1:5432"),
    ('connection failed: connection to server at "127.0.0.1", port 5432 failed: FATAL:  database "soc" does not exist', "The database 'soc' does not exist"),
    ("something unexpected", "Cannot use the database at 127.0.0.1:5432 (OperationalError)"),
])
def test_connection_problems_are_explained_in_plain_words(reason, expected):
    from sqlalchemy.exc import OperationalError

    store = SqlStore(make_engine("postgresql+psycopg://soc:s3cretpw@127.0.0.1:5432/soc"))
    message = store._explain_connection_error(OperationalError("SELECT 1", {}, Exception(reason)))
    assert expected in message
    assert "s3cretpw" not in message


def test_a_server_that_checks_passwords_refuses_a_wrong_one_with_a_clear_message(empty_engine):
    if empty_engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL only")
    wrong = make_engine(empty_engine.url.set(password="not-the-password").render_as_string(hide_password=False))
    try:
        with wrong.connect():
            pytest.skip("this test server accepts any password (trust authentication)")
    except Exception:  # noqa: BLE001 - the expected path: the server says no
        pass
    with pytest.raises(RuntimeError, match="refused the password for user"):
        SqlStore(wrong).check_schema()
    wrong.dispose()


def test_a_missing_database_is_explained(empty_engine):
    if empty_engine.dialect.name != "postgresql":
        pytest.skip("PostgreSQL only")
    missing = make_engine(empty_engine.url.set(database="no_such_database_test").render_as_string(hide_password=False))
    with pytest.raises(RuntimeError, match="does not exist"):
        SqlStore(missing).check_schema()
    missing.dispose()


# --------------------------------------------------------------------------- #
# REST: tickets, events, background investigation
# --------------------------------------------------------------------------- #
def test_the_ticket_route_gives_a_fresh_no_store_ticket(client):
    first, second = client.post("/api/v1/ws/tickets"), client.post("/api/v1/ws/tickets")
    assert first.status_code == 201 and first.headers["cache-control"] == "no-store"
    assert first.json()["ticket"] != second.json()["ticket"] and first.json()["expires_in_seconds"] == 30


def test_events_can_be_read_in_pages(client):
    page = client.get("/api/v1/incidents/inc-001/events", params={"after_sequence": 3, "limit": 2}).json()
    assert [e["sequence"] for e in page["items"]] == [4, 5] and page["last_sequence"] == 5
    rest = client.get("/api/v1/incidents/inc-001/events", params={"after_sequence": 5}).json()
    assert [e["sequence"] for e in rest["items"]] == [6, 7] and rest["last_sequence"] == 7
    empty = client.get("/api/v1/incidents/inc-001/events", params={"after_sequence": 7}).json()
    assert empty["items"] == [] and empty["last_sequence"] == 7
    assert client.get("/api/v1/incidents/inc-missing/events").status_code == 404
    assert client.get("/api/v1/incidents/inc-001/events", params={"limit": 0}).status_code == 422


def test_the_investigation_route_answers_queued_and_finishes_in_the_background(store):
    app = create_app(store, runner=MockRunner(step_delay=0.05), settings=settings_for_tests())
    app.dependency_overrides[get_current_user] = lambda: User(id="analyst-01", role="analyst")
    incident_id = new_incident(store, 10)
    with TestClient(app) as client:
        r = client.post(f"/api/v1/incidents/{incident_id}/investigations", headers={"Idempotency-Key": "key-rest-0001"})
        assert r.status_code == 202 and r.json()["status"] == "queued"
        job_id = r.json()["job_id"]
        wait_for(lambda: client.get(f"/api/v1/investigations/{job_id}").json()["status"] == "completed")
        assert client.get(f"/api/v1/investigations/{job_id}").json()["result"]["classification"] == "suspected_brute_force"
        again = client.post(f"/api/v1/incidents/{incident_id}/investigations", headers={"Idempotency-Key": "key-rest-0001"})
        assert again.json()["job_id"] == job_id


# --------------------------------------------------------------------------- #
# WebSocket
# --------------------------------------------------------------------------- #
def open_socket(client, token=None, origin="http://testserver", headers=None):
    token = token or client.post("/api/v1/ws/tickets").json()["ticket"]
    all_headers = ({"origin": origin} if origin else {}) | (headers or {})
    return client.websocket_connect(f"/api/v1/ws/incidents?token={token}", headers=all_headers)


def subscribe(ws, incident_id="inc-001", last_sequence=0):
    ws.send_json({"schema_version": "1.0", "action": "subscribe", "incident_id": incident_id, "last_sequence": last_sequence})
    return ws.receive_json()


def test_subscribing_replays_the_history_then_streams_new_events(client):
    with open_socket(client) as ws:
        assert subscribe(ws) == {"schema_version": "1.0", "kind": "subscribed", "incident_id": "inc-001"}
        history = [ws.receive_json() for _ in range(SEED_EVENTS)]
        assert [e["sequence"] for e in history] == list(range(1, SEED_EVENTS + 1))
        assert history[2]["type"] == "investigation.agent_step.completed"
        assert history[2]["payload"]["message"] == "Severity classified as high"

        r = client.post("/api/v1/incidents/inc-001/investigations", headers={"Idempotency-Key": "key-ws-0001"})
        assert r.status_code == 202
        live = [ws.receive_json() for _ in range(8)]
        assert [e["sequence"] for e in live] == list(range(SEED_EVENTS + 1, SEED_EVENTS + 9))
        assert [e["type"] for e in live][0] == "investigation.queued" and live[-1]["type"] == "incident.status_changed"
        assert len({e["event_id"] for e in live}) == 8


def test_last_sequence_replays_only_newer_events(client):
    with open_socket(client) as ws:
        subscribe(ws, last_sequence=5)
        assert [ws.receive_json()["sequence"] for _ in range(2)] == [6, 7]


@pytest.mark.parametrize("token", ["", "garbage-token", "x" * 40])
def test_a_missing_or_wrong_ticket_is_closed_with_4401(client, token):
    with pytest.raises(WebSocketDisconnect) as caught:
        with client.websocket_connect(f"/api/v1/ws/incidents?token={token}", headers={"origin": "http://testserver"}) as ws:
            ws.receive_text()
    assert caught.value.code == 4401


def test_a_ticket_cannot_be_used_twice(client):
    ticket = client.post("/api/v1/ws/tickets").json()["ticket"]
    with open_socket(client, token=ticket) as ws:
        assert subscribe(ws)["kind"] == "subscribed"
    with pytest.raises(WebSocketDisconnect) as caught:
        with open_socket(client, token=ticket) as ws:
            ws.receive_text()
    assert caught.value.code == 4401


def test_a_page_from_another_site_cannot_open_a_websocket(client):
    ticket = client.post("/api/v1/ws/tickets").json()["ticket"]
    with pytest.raises(WebSocketDisconnect) as caught:
        with open_socket(client, token=ticket, origin="http://evil.example") as ws:
            ws.receive_text()
    assert caught.value.code == 1008
    # the refused attempt did not use up the ticket
    with open_socket(client, token=ticket) as ws:
        assert subscribe(ws)["kind"] == "subscribed"


def test_extra_origins_can_be_allowed_and_scripts_without_origin_still_need_a_ticket(store):
    app = create_app(store, inline_jobs=True, settings=settings_for_tests(allowed_origins="https://app.example/"))
    app.dependency_overrides[get_current_user] = lambda: User(id="analyst-01", role="analyst")
    client = TestClient(app)
    with open_socket(client, origin="https://app.example") as ws:
        assert subscribe(ws)["kind"] == "subscribed"
    with open_socket(client, origin=None) as ws:  # no Origin header: a script, not a browser
        assert subscribe(ws)["kind"] == "subscribed"
    with pytest.raises(WebSocketDisconnect) as caught:
        with open_socket(client, token="garbage", origin=None) as ws:
            ws.receive_text()
    assert caught.value.code == 4401


def test_an_unknown_incident_gets_an_error_message_and_the_connection_stays_open(client):
    with open_socket(client) as ws:
        reply = subscribe(ws, "inc-missing")
        assert reply["kind"] == "error" and reply["code"] == "NOT_FOUND" and reply["incident_id"] == "inc-missing"
        assert subscribe(ws)["kind"] == "subscribed"


def test_bad_messages_are_answered_and_bad_frames_close_the_connection(client):
    with open_socket(client) as ws:
        ws.send_text("this is not json")
        assert ws.receive_json()["code"] == "VALIDATION_ERROR"
        ws.send_json({"action": "broadcast", "incident_id": "inc-001"})
        assert ws.receive_json()["code"] == "VALIDATION_ERROR"
        ws.send_json({"action": "subscribe", "incident_id": "inc-001", "last_sequence": -1})
        assert ws.receive_json()["code"] == "VALIDATION_ERROR"
        assert subscribe(ws)["kind"] == "subscribed"  # still working
    with open_socket(client) as ws:
        ws.send_bytes(b"binary")
        with pytest.raises(WebSocketDisconnect) as caught:
            ws.receive_text()
        assert caught.value.code == 1003
    with open_socket(client) as ws:
        ws.send_text("x" * 5000)
        with pytest.raises(WebSocketDisconnect) as caught:
            ws.receive_text()
        assert caught.value.code == 1009


def test_unsubscribing_stops_the_events_of_that_incident(client, store):
    other = new_incident(store, 11)
    with open_socket(client) as ws:
        subscribe(ws, "inc-001", last_sequence=SEED_EVENTS)
        subscribe(ws, other)
        ws.send_json({"action": "unsubscribe", "incident_id": "inc-001"})
        assert ws.receive_json() == {"schema_version": "1.0", "kind": "unsubscribed", "incident_id": "inc-001"}
        store.emit("inc-001", "incident.status_changed", {"status": "investigating"}, "corr-u")  # must not arrive
        store.emit(other, "incident.status_changed", {"status": "investigating"}, "corr-u")
        event = ws.receive_json()
        assert event["incident_id"] == other


def test_the_number_of_subscriptions_per_connection_is_limited(client, store, monkeypatch):
    monkeypatch.setattr(ws_module, "MAX_SUBSCRIPTIONS", 2)
    ids = [new_incident(store, 20 + i) for i in range(3)]
    with open_socket(client) as ws:
        assert subscribe(ws, ids[0])["kind"] == "subscribed"
        assert subscribe(ws, ids[1])["kind"] == "subscribed"
        assert subscribe(ws, ids[0])["kind"] == "subscribed"  # the same incident again is fine
        reply = subscribe(ws, ids[2])
        assert reply["kind"] == "error" and reply["code"] == "RATE_LIMITED"


# --------------------------------------------------------------------------- #
# All actions of an incident (a later failed investigation must not hide earlier proposals)
# --------------------------------------------------------------------------- #
def test_the_action_list_keeps_every_proposal_even_after_a_later_investigation_failed(store):
    good = InvestigationService(store, MockRunner(), inline=True)
    incident_id = new_incident(store, 30)
    start(good, incident_id, "key-act-0001")
    first = [p.action_id for p, _, _ in store.list_action_views(incident_id)]
    assert len(first) == 1

    bad = InvestigationService(store, FailingRunner(), inline=True)
    start(bad, incident_id, "key-act-0002")
    assert store.get_incident(incident_id).status.value == "failed"
    assert [p.action_id for p, _, _ in store.list_action_views(incident_id)] == first  # still there


def test_the_actions_route_lists_proposals_with_their_decisions(client):
    r = client.get("/api/v1/incidents/inc-001/actions")
    assert r.status_code == 200 and r.json()["incident_id"] == "inc-001"
    items = r.json()["items"]
    assert [i["proposal"]["action_id"] for i in items] == ["act-001"] and items[0]["decision"] is None
    assert client.get("/api/v1/incidents/inc-missing/actions").status_code == 404
    client.post("/api/v1/incidents/inc-001/investigations", headers={"Idempotency-Key": "key-act-route-1"})
    assert len(client.get("/api/v1/incidents/inc-001/actions").json()["items"]) == 2
