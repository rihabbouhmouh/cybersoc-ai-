"""Canonical IDs, guarded writes and isolated live Neo4j topology checks."""
from datetime import datetime, timedelta, timezone
import json
import os
import re
from uuid import uuid4
from types import SimpleNamespace
from unittest.mock import patch

from neo4j import Query
import pytest
from pydantic import ValidationError

from knowledge_graph.canonical_incidents import (
    AlertBinding, IncidentSnapshot, IncidentGraphStore, plan, META, ROOTS, RELATIONSHIPS,
)
from knowledge_graph.view_contracts import IncidentGraphResult
from contracts.models import AlertEvent, Incident

NOW = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)


def snapshot(suffix="one", *, incident_id=None, source_ip="203.0.113.10", host_id="host-canonical", synthetic=True):
    event = AlertEvent.model_validate_json(json.dumps({
        "schema_version": "1.0", "correlation_id": "fixture-canonical",
        "event_id": "event-" + suffix, "source": "wazuh", "occurred_at": NOW.isoformat(),
        "alert": {"external_id": "external-" + suffix, "title": "Synthetic source alert",
            "severity": "high", "source_ip": source_ip, "target_host_id": host_id,
            "rule_id": "fixture-rule", "summary": "PRIVATE-FIXTURE-SUMMARY"}}))
    incident = Incident(correlation_id="fixture-canonical", incident_id=incident_id or "inc-" + suffix,
        created_at=NOW, updated_at=NOW, status="new", severity="high", title="Synthetic incident",
        alert_ids=[event.event_id])
    return IncidentSnapshot(incident=incident, alerts=[AlertBinding(alert_id="alr-" + suffix, event=event)],
                            synthetic=synthetic)


def test_mapping_retains_backend_and_event_ids_and_does_not_invent_findings():
    data = snapshot(incident_id="inc-actual-format/' quoted")
    result = plan(data)
    assert result["incident_id"] == data.incident.incident_id
    assert result["event_ids"] == ["event-one"]
    assert result["rows"][0]["alert_id"] == "alr-one"
    assert result["rows"][0]["event_id"] == "event-one"
    assert result["rows"][0]["host_id"] == "host-canonical"
    assert "PRIVATE-FIXTURE-SUMMARY" not in json.dumps(result)
    assert not {"user_id", "techniques", "cve_id", "malware"} & result["rows"][0].keys()
    assert not any("demo-" in value for value in result["event_ids"])


def test_missing_optional_entities_are_not_replaced_by_fake_ids():
    row = plan(snapshot(source_ip=None, host_id=None))["rows"][0]
    assert row["source_ip"] is None and row["host_id"] is None


@pytest.mark.parametrize("change", ["missing_binding", "wrong_event", "duplicate_event", "duplicate_alert", "duplicate_reference"])
def test_snapshot_rejects_ambiguous_or_incomplete_mapping(change):
    data = snapshot().model_dump(mode="json")
    if change == "missing_binding":
        data["alerts"] = []
    elif change == "wrong_event":
        data["incident"]["alert_ids"] = ["different-event"]
    elif change == "duplicate_reference":
        data["incident"]["alert_ids"] *= 2
    elif change == "duplicate_event":
        data["alerts"].append({**data["alerts"][0], "alert_id": "another-backend-alert"})
    else:
        other = snapshot("two").model_dump(mode="json")["alerts"][0]
        other["alert_id"] = data["alerts"][0]["alert_id"]
        data["alerts"].append(other)
        data["incident"]["alert_ids"].append(other["event"]["event_id"])
    with pytest.raises(ValidationError):
        IncidentSnapshot.model_validate_json(json.dumps(data))


def test_equal_event_instants_hash_identically_across_timezones():
    first = snapshot()
    other = first.model_dump(mode="json")
    other["alerts"][0]["event"]["occurred_at"] = "2026-12-03T13:00:00+01:00"
    second = IncidentSnapshot.model_validate_json(json.dumps(other))
    assert plan(first)["rows"][0]["event_sha256"] == plan(second)["rows"][0]["event_sha256"]


class NeverDriver:
    def session(self, **kwargs):
        pytest.fail("Unauthorized or invalid request reached the database")


def test_writes_reads_and_schema_are_denied_by_default_before_database_calls():
    store = IncidentGraphStore(NeverDriver())
    with pytest.raises(PermissionError):
        store.initialize()
    with pytest.raises(PermissionError):
        store.ingest(snapshot())
    with pytest.raises(PermissionError):
        store.read_incident_graph("inc-one", "corr")


def test_scope_and_limits_are_validated_before_database_calls():
    for namespace in ("student3_graph_demo_v1", "student3_attack20_1_stage_v1", "unrestricted", "student3_soc_'; MATCH (n) RETURN n"):
        with pytest.raises(ValueError):
            IncidentGraphStore(NeverDriver(), namespace=namespace)
    store = IncidentGraphStore(NeverDriver(), authorize_read=lambda _: True)
    with pytest.raises(ValueError):
        store.read_incident_graph("inc-one", "corr", max_nodes=501)
    with pytest.raises(ValueError):
        store.read_incident_graph(" " * 3, "corr")


def test_model_copy_cannot_bypass_validation_before_ingestion():
    store = IncidentGraphStore(NeverDriver(), authorize_write=lambda *_: True)
    with pytest.raises(ValidationError):
        store.ingest(snapshot().model_copy(update={"alerts": []}))
    data = snapshot().model_dump(mode="json") | {"authorized": True}
    with pytest.raises(ValidationError):
        IncidentSnapshot.model_validate_json(json.dumps(data))


def test_connection_loads_private_namespace_before_selection_without_mutating_rag_store(monkeypatch, tmp_path):
    from knowledge_graph import store as base
    from knowledge_graph.canonical_incidents import connect_canonical_graph
    (tmp_path / ".env").write_text("NEO4J_INCIDENT_NAMESPACE=student3_soc_local_config\n", encoding="utf-8")
    existing = SimpleNamespace(driver=object(), database="neo4j", timeout=5,
                               namespace="student3_graph_demo_v1")
    monkeypatch.setattr(base, "ROOT", tmp_path)
    monkeypatch.setattr(base, "connect", lambda write=False: existing)
    with patch.dict(os.environ):
        os.environ.pop("NEO4J_INCIDENT_NAMESPACE", None)
        connection = connect_canonical_graph()
        assert connection.namespace == "student3_soc_local_config"
        assert existing.namespace == "student3_graph_demo_v1"


def test_read_reuses_existing_view_contract_and_excludes_private_event_fields():
    store = IncidentGraphStore(NeverDriver(), authorize_read=lambda incident: incident == "inc-one")
    roots = [{"labels": ["Alert"], "properties": {"id": "alr-one", "name": "Alert", "synthetic": False,
                "event_id": "event-one", "password": "NEVER-EXPORT"}}]
    rows = [{"source_labels": ["IP"], "source_properties": {"id": "203.0.113.10", "synthetic": False},
             "target_labels": ["Alert"], "target_properties": roots[0]["properties"], "relation": "SOURCE_OF"}]
    calls = []
    def read(query, **params):
        calls.append((query, params))
        return [{"version": "soc-incidents-v1", "synthetic": False}] if query == META else roots if query == ROOTS else rows
    store._read = read
    result = store.read_incident_graph("inc-one", "corr", trace_id="trace")
    assert result.trace_id == "trace" and result.incident_id == "inc-one"
    assert {node.data.entity_id for node in result.result.nodes} == {"alr-one", "203.0.113.10"}
    assert "NEVER-EXPORT" not in result.model_dump_json() and '"event_id"' not in result.model_dump_json()
    IncidentGraphResult.model_validate_json(result.model_dump_json())
    assert calls[-1][0] == RELATIONSHIPS and calls[-1][1]["alert_ids"] == ["alr-one"]
    before = list(calls)
    with pytest.raises(PermissionError):
        store.read_incident_graph("another-incident", "corr")
    assert calls == before


@pytest.fixture
def live_store():
    if os.getenv("CYBERSOC_INCIDENT_GRAPH_INTEGRATION") != "1":
        pytest.skip("Opt-in writes to a uniquely named synthetic Neo4j test namespace")
    from knowledge_graph.store import connect
    base = connect(write=True)
    namespace = "student3_soc_test_" + uuid4().hex
    store = IncidentGraphStore(base.driver, database=base.database, namespace=namespace, timeout=base.timeout,
        authorize_write=lambda operation, identity: True, authorize_read=lambda incident: True)
    initialized = False
    try:
        store.initialize(synthetic=True)
        initialized = True
        yield store
    finally:
        # Delete only this test's generated namespace; no production/default data.
        assert re.fullmatch(r"student3_soc_test_[a-f0-9]{32}", namespace)
        try:
            if initialized:
                with base.driver.session(database=base.database) as session:
                    session.run(Query("MATCH (n {namespace:$namespace}) DETACH DELETE n", timeout=base.timeout),
                                namespace=namespace).consume()
        finally:
            store.close()


def counts(store):
    return store._read("MATCH (n {namespace:$namespace}) RETURN labels(n) AS labels,count(n) AS count ORDER BY labels")


def test_live_idempotent_ingestion_canonical_ids_and_bounded_view(live_store):
    data = snapshot(incident_id="inc-canonical/quote' value")
    live_store.ingest(data)
    before = counts(live_store)
    live_store.ingest(data)
    assert counts(live_store) == before
    view = live_store.read_incident_graph(data.incident.incident_id, "corr")
    assert {node.data.entity_id for node in view.result.nodes} == {"alr-one", "203.0.113.10", "host-canonical"}
    assert {edge.type for edge in view.result.edges} == {"SOURCE_OF", "TARGETS"}
    assert all(node.data.synthetic is True for node in view.result.nodes)
    limited = live_store.read_incident_graph(data.incident.incident_id, "corr", max_nodes=1)
    assert limited.result.truncated and len(limited.result.nodes) == 1 and not limited.result.edges
    assert not live_store.read_incident_graph("inc-absent", "corr").result.nodes


def test_live_concurrent_upserts_are_idempotent(live_store):
    from concurrent.futures import ThreadPoolExecutor
    data = snapshot()
    live_store.ingest(data)
    before = counts(live_store)
    with ThreadPoolExecutor(max_workers=2) as workers:
        receipts = list(workers.map(live_store.ingest, [data, data]))
    assert len(receipts) == 2
    assert counts(live_store) == before


def test_live_shared_entities_do_not_leak_another_incidents_alert(live_store):
    live_store.ingest(snapshot("one"))
    live_store.ingest(snapshot("two"))
    for suffix in ("one", "two"):
        view = live_store.read_incident_graph("inc-" + suffix, "corr")
        assert [node.data.entity_id for node in view.result.nodes if node.type == "Alert"] == ["alr-" + suffix]
        assert len(view.result.nodes) == 3


def test_live_ids_generated_by_the_backend_are_kept_without_demo_aliases(live_store):
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("alembic")
    from backend.db.engine import make_engine
    from backend.db.migrate import upgrade
    from backend.store import SqlStore
    engine = make_engine("sqlite+pysqlite://")
    try:
        upgrade(engine)
        backend = SqlStore(engine)
        event = snapshot("backend-generated").alerts[0].event
        alert_id, incident_id, _ = backend.add_alert(event)
        canonical = IncidentSnapshot(incident=backend.get_incident(incident_id),
            alerts=[AlertBinding(alert_id=alert_id, event=event)], synthetic=True)
        assert canonical.incident.alert_ids == [event.event_id]
        live_store.ingest(canonical)
        live_store.ingest(canonical)
        view = live_store.read_incident_graph(incident_id, "corr")
        assert view.incident_id == incident_id
        assert [node.data.entity_id for node in view.result.nodes if node.type == "Alert"] == [alert_id]
        rows = live_store._read("MATCH (e:SOCEvent {namespace:$namespace}) WHERE e.incident_id=$incident_id "
                               "RETURN e.id AS event_id,e.alert_id AS alert_id", incident_id=incident_id)
        assert rows == [{"event_id": event.event_id, "alert_id": alert_id}]
    finally:
        engine.dispose()


def test_live_ownership_content_and_stale_updates_are_rejected_atomically(live_store):
    data = snapshot()
    live_store.ingest(data)
    before = counts(live_store)
    for changed in (
        {"incident": {**data.model_dump(mode="json")["incident"], "incident_id": "another-incident"}},
        {"alerts": [{**data.model_dump(mode="json")["alerts"][0], "event": {
            **data.model_dump(mode="json")["alerts"][0]["event"], "alert": {
                **data.model_dump(mode="json")["alerts"][0]["event"]["alert"], "summary": "changed immutable event"}}}]},
    ):
        value = IncidentSnapshot.model_validate_json(json.dumps(data.model_dump(mode="json") | changed))
        with pytest.raises(ValueError):
            live_store.ingest(value)
        assert counts(live_store) == before
    later = data.model_copy(update={"incident": data.incident.model_copy(update={"updated_at": NOW + timedelta(seconds=1)})})
    live_store.ingest(later)
    with pytest.raises(ValueError):
        live_store.ingest(data)
    with pytest.raises(RuntimeError):
        live_store.ingest(data.model_copy(update={"synthetic": False}))

