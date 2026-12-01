"""Database tests: migrations, safety rules enforced by the database itself, concurrency, restart.

Every test runs on SQLite, and on PostgreSQL too when TEST_DATABASE_URL is set.
"""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

# Must come first: it skips this whole module when SQLAlchemy or Alembic are not installed.
from _backend_support import NOW, ROOT, clock, db_kind, empty_engine, store  # noqa: F401
from alembic.autogenerate import compare_metadata  # noqa: E402
from alembic.migration import MigrationContext  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.exc import DBAPIError, IntegrityError  # noqa: E402

from backend import gate
from backend.auth import User
from backend.db import migrate
from backend.db import models as m
from backend.db.base import Base, UTCDateTime
from backend.db.engine import make_engine
from backend.errors import ApiError
from backend.jobs import InvestigationService
from backend.runner import MockRunner
from backend.store import SqlStore
from contracts.models import ActionDecision, AlertEvent, ErrorCode, Evidence, InvestigationMode

EXAMPLES = ROOT / "contracts" / "examples"
ANALYST = User(id="analyst-01", role="analyst")


def new_event(n: int) -> AlertEvent:
    data = json.loads((EXAMPLES / "alert_event.json").read_text(encoding="utf-8"))
    data["event_id"] = f"evt-db-{n}"
    data["alert"]["external_id"] = f"ext-db-{n}"
    return AlertEvent.model_validate_json(json.dumps(data))


def make_decision(store: SqlStore, **changes) -> ActionDecision:
    data = {
        "schema_version": "1.0", "correlation_id": "corr-db", "decision_id": "dec-db-1",
        "action_id": "act-001", "decision": "approved", "approved_by": "analyst-01",
        "decided_at": NOW.isoformat(), "proposal_hash": store.get_proposal("act-001").proposal_hash,
    } | changes
    return ActionDecision.model_validate(data)


def run_sql(engine, sql: str) -> None:
    with engine.begin() as connection:
        connection.exec_driver_sql(sql)


# --------------------------------------------------------------------------- #
# Migrations
# --------------------------------------------------------------------------- #
def test_migration_matches_the_models(empty_engine):
    migrate.upgrade(empty_engine)
    with empty_engine.connect() as connection:
        differences = compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True}),
                                       Base.metadata)
    assert differences == []


def test_migration_can_be_reversed_and_replayed(empty_engine):
    migrate.upgrade(empty_engine)
    assert migrate.is_up_to_date(empty_engine)
    migrate.downgrade(empty_engine)
    assert migrate.current_revision(empty_engine) is None
    migrate.upgrade(empty_engine)
    assert migrate.is_up_to_date(empty_engine)


def test_check_schema_tells_you_the_fix(empty_engine):
    unmigrated = SqlStore(empty_engine)
    with pytest.raises(RuntimeError, match="alembic"):
        unmigrated.check_schema()
    migrate.upgrade(empty_engine)
    unmigrated.check_schema()


# --------------------------------------------------------------------------- #
# Rules the database enforces even if application code is wrong
# --------------------------------------------------------------------------- #
def test_audit_log_cannot_be_changed_or_deleted(store):
    count = len(store.list_audit())
    assert count >= 1
    with pytest.raises(DBAPIError, match="append-only"):
        run_sql(store.engine, "UPDATE audit_events SET actor = 'attacker'")
    with pytest.raises(DBAPIError, match="append-only"):
        run_sql(store.engine, "DELETE FROM audit_events")
    assert len(store.list_audit()) == count
    assert all(event.actor != "attacker" for event in store.list_audit())


def test_audit_log_cannot_be_truncated(store):
    if store.engine.dialect.name != "postgresql":
        pytest.skip("TRUNCATE protection exists on PostgreSQL only (SQLite has no TRUNCATE)")
    with pytest.raises(DBAPIError, match="append-only"):
        run_sql(store.engine, "TRUNCATE audit_events")


def test_recorded_decisions_cannot_be_changed_or_deleted(store):
    gate.decide(store, "act-001", make_decision(store), ANALYST, "corr-db")
    with pytest.raises(DBAPIError, match="append-only"):
        run_sql(store.engine, "UPDATE action_decisions SET decision = 'rejected'")
    with pytest.raises(DBAPIError, match="append-only"):
        run_sql(store.engine, "DELETE FROM action_decisions")
    assert store.get_action_view("act-001")[1].decision.value == "approved"


@pytest.mark.parametrize("sql", [
    "UPDATE action_proposals SET action_type = 'isolate_host' WHERE action_id = 'act-001'",
    "UPDATE action_proposals SET parameters = '{\"ip\": \"198.51.100.99\", \"duration_minutes\": 1440}' WHERE action_id = 'act-001'",
    "UPDATE action_proposals SET expires_at = '2030-01-01 00:00:00' WHERE action_id = 'act-001'",
    "UPDATE action_proposals SET proposal_hash = 'sha256:" + "0" * 64 + "' WHERE action_id = 'act-001'",
    "UPDATE action_proposals SET incident_id = 'inc-other' WHERE action_id = 'act-001'",
    "DELETE FROM action_proposals WHERE action_id = 'act-001'",
], ids=["action_type", "parameters", "expires_at", "proposal_hash", "incident_id", "delete"])
def test_a_stored_proposal_cannot_be_altered(store, sql):
    before = store.get_proposal("act-001")
    with pytest.raises(DBAPIError):
        run_sql(store.engine, sql)
    assert store.get_proposal("act-001") == before


def test_a_proposal_status_may_change(store):
    run_sql(store.engine, "UPDATE action_proposals SET status = 'expired' WHERE action_id = 'act-001'")


def test_database_allows_only_one_decision_per_action(store):
    hash_ = store.get_proposal("act-001").proposal_hash

    def row(n: int) -> m.DecisionRow:
        return m.DecisionRow(decision_id=f"dec-x{n}", action_id="act-001", proposal_hash=hash_, decision="approved",
                             approved_by="analyst-01", decided_at=NOW, received_payload={}, stored_payload={})

    with store.session() as s:
        s.add(row(1))
    with pytest.raises(IntegrityError):
        with store.session() as s:
            s.add(row(2))


def test_database_refuses_a_decision_carrying_the_wrong_hash(store):
    with pytest.raises(IntegrityError):
        with store.session() as s:
            s.add(m.DecisionRow(decision_id="dec-bad", action_id="act-001", proposal_hash="sha256:" + "f" * 64,
                                decision="approved", approved_by="analyst-01", decided_at=NOW,
                                received_payload={}, stored_payload={}))


def test_database_refuses_orphans(store):
    with pytest.raises(ApiError) as caught:
        store.add_evidence("inc-does-not-exist", [])
    assert caught.value.status_code == 404
    with pytest.raises(IntegrityError):
        with store.session() as s:
            s.add(m.EvidenceRow(evidence_id="ev-orphan", incident_id="inc-does-not-exist", retrieved_at=NOW, payload={}))


def test_naive_timestamps_are_refused_before_reaching_the_database():
    with pytest.raises(ValueError, match="timezone"):
        UTCDateTime().process_bind_param(NOW.replace(tzinfo=None), None)


# --------------------------------------------------------------------------- #
# Decision scope: lock and transaction behaviour
# --------------------------------------------------------------------------- #
def test_decision_scope_makes_a_second_decider_wait(store):
    order: list[str] = []
    entered = threading.Event()

    def first():
        with store.decision_scope("act-001"):
            order.append("first in")
            entered.set()
            time.sleep(0.6)
            order.append("first out")

    def second():
        entered.wait(5)
        with store.decision_scope("act-001"):
            order.append("second in")

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(15)
    assert order == ["first in", "first out", "second in"]


def test_an_unexpected_error_rolls_everything_back(store):
    before = len(store.list_audit())
    with pytest.raises(RuntimeError):
        with store.decision_scope("act-001") as scope:
            scope.audit("test.staged", "tester", "accepted", "corr-t")
            raise RuntimeError("boom")
    assert len(store.list_audit()) == before


def test_a_deliberate_refusal_keeps_its_audit_entry(store):
    with pytest.raises(ApiError):
        with store.decision_scope("act-001") as scope:
            scope.audit("test.refusal", "tester", "refused", "corr-t")
            raise ApiError(409, ErrorCode.CONFLICT, "no")
    assert "test.refusal" in [event.event_type for event in store.list_audit()]


def test_only_one_of_many_simultaneous_deciders_wins(store):
    base = make_decision(store)

    def attempt(n: int) -> str:
        try:
            gate.decide(store, "act-001", base.model_copy(update={"decision_id": f"dec-race-{n}"}), ANALYST, "corr-race")
            return "ok"
        except ApiError as exc:
            return exc.code.value

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(attempt, range(10)))
    assert results.count("ok") == 1
    assert results.count("ACTION_ALREADY_DECIDED") == 9
    with store.session() as s:
        assert s.scalar(select(func.count()).select_from(m.DecisionRow)) == 1


# --------------------------------------------------------------------------- #
# Idempotency under simultaneous requests
# --------------------------------------------------------------------------- #
def test_the_same_alert_sent_at_once_makes_one_incident(store):
    event = new_event(1)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: store.add_alert(event), range(8)))
    assert len({incident_id for _, incident_id, _ in results}) == 1
    assert sum(1 for _, _, created in results if created) == 1


def test_the_same_investigation_key_sent_at_once_makes_one_job(store):
    _, incident_id, _ = store.add_alert(new_event(2))

    def create(_):
        return store.create_job(incident_id, "key-concurrent-1", InvestigationMode.hybrid_rag, None, "analyst-01", "corr-x")

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(create, range(8)))
    assert len({job.job_id for job, _ in results}) == 1
    assert sum(1 for _, request in results if request is not None) == 1  # only one caller may start the run
    with store.session() as s:
        jobs = s.scalar(select(func.count()).select_from(m.JobRow).where(m.JobRow.incident_id == incident_id))
    assert jobs == 1


def test_an_event_id_cannot_be_reused_by_a_different_alert(store):
    store.add_alert(new_event(3))
    clash = json.loads(new_event(3).model_dump_json())
    clash["alert"]["external_id"] = "another-external-id"
    with pytest.raises(ApiError) as caught:
        store.add_alert(AlertEvent.model_validate_json(json.dumps(clash)))
    assert caught.value.status_code == 409


# --------------------------------------------------------------------------- #
# Persistence and data fidelity
# --------------------------------------------------------------------------- #
def test_data_survives_a_restart(store, clock):
    _, incident_id, _ = store.add_alert(new_event(4))
    InvestigationService(store, MockRunner(), inline=True).start(
        incident_id, "key-restart-1", InvestigationMode.hybrid_rag, None, "analyst-01", "corr-r")
    url = store.engine.url.render_as_string(hide_password=False)
    store.engine.dispose()  # "stop the server"

    engine = make_engine(url)  # "start it again"
    try:
        again = SqlStore(engine, clock=lambda: clock["now"])
        again.check_schema()
        incident = again.get_incident(incident_id)
        assert incident.status.value == "awaiting_approval"
        assert len(again.list_evidence(incident_id)) == 1
        assert "investigation.requested" in [event.event_type for event in again.list_audit()]
    finally:
        engine.dispose()


def test_timestamps_come_back_timezone_aware_and_unchanged(store):
    created = store.get_incident("inc-001").created_at
    assert created.tzinfo is not None
    assert created == NOW - __import__("datetime").timedelta(minutes=5)


def test_evidence_with_provenance_round_trips_unchanged(store):
    import hashlib

    text = "Brute Force technique"
    item = Evidence.model_validate_json(json.dumps({
        "evidence_id": "ev-db-prov", "source_type": "mitre", "source_ref": "T1110", "text_excerpt": text,
        "score": 0.9, "retrieved_at": "2026-11-12T10:00:00Z",
        "provenance": {
            "source_url": "https://attack.mitre.org/techniques/T1110/", "content_kind": "project_authored_summary",
            "corpus_version": "v1", "content_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "manifest_sha256": "0" * 64, "review_status": "development_source_checked",
            "validation_status": "manifest_matched", "reviewed_on": "2026-11-01"},
    }))
    store.add_evidence("inc-001", [item])
    assert item in store.list_evidence("inc-001")


def test_evidence_keeps_insertion_order(store):
    def make(n: int) -> Evidence:
        return Evidence.model_validate_json(json.dumps({
            "evidence_id": f"ev-order-{n}", "source_type": "mitre", "source_ref": "T1110",
            "text_excerpt": f"text {n}", "score": 0.5, "retrieved_at": "2026-11-12T10:00:00Z"}))

    store.add_evidence("inc-001", [make(1), make(2), make(3)])
    ids = [e.evidence_id for e in store.list_evidence("inc-001")]
    assert ids[-3:] == ["ev-order-1", "ev-order-2", "ev-order-3"]


def test_audit_entries_keep_their_order(store):
    store.add_alert(new_event(5))
    types = [event.event_type for event in store.list_audit()]
    assert types.index("demo.seeded") < types.index("alert.received")
