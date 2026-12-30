"""Incident inbox is a bounded, personal view; acknowledgements cannot change workflow."""
import json
from datetime import timedelta

from sqlalchemy import inspect, select

from _backend_support import NOW, ROOT, app, client, clock, db_kind, empty_engine, store  # noqa: F401
from backend.auth import User, get_current_user
from backend.db import migrate, models as m
from backend.db.seed import seed_demo
from backend.store import SqlStore

PATH = "/api/v1/notifications"


def inbox(client):
    response = client.get(PATH)
    assert response.status_code == 200, response.text
    return response.json()


def acknowledge(client, ids):
    response = client.post(PATH + "/read", json={"incident_ids": ids})
    assert response.status_code == 200, response.text
    return response.json()


def new_alert(client, n):
    payload = json.loads((ROOT / "contracts/examples/alert_event.json").read_text())
    payload["event_id"] = f"evt-inbox-{n}"
    payload["alert"]["external_id"] = f"inbox-{n}"
    response = client.post("/api/v1/alerts", json=payload)
    assert response.status_code == 202, response.text
    return response.json()["incident_id"]


def test_personal_receipts_are_persistent_idempotent_and_independent(client, app, store):
    initial = inbox(client)
    assert initial["unread_count"] == 1
    assert initial["items"][0]["incident_id"] == "inc-001"
    assert initial["items"][0]["read"] is False
    incident_before = store.get_incident("inc-001")
    action_before = client.get("/api/v1/actions/act-001").json()["proposal"]
    first = acknowledge(client, ["inc-001", "inc-001", "unknown"])
    assert first["unread_count"] == 0 and first["items"][0]["read"]
    assert acknowledge(client, ["inc-001"])["unread_count"] == 0
    with store.session() as session:
        receipts = session.scalars(select(m.NotificationReadRow)).all()
        assert len(receipts) == 1 and receipts[0].user_id == "analyst-01"
    app.dependency_overrides[get_current_user] = lambda: User("viewer-01", "viewer")
    assert inbox(client)["unread_count"] == 1
    assert acknowledge(client, ["inc-001"])["unread_count"] == 0
    app.dependency_overrides[get_current_user] = lambda: User("admin-01", "admin")
    assert inbox(client)["unread_count"] == 1
    app.dependency_overrides[get_current_user] = lambda: User("analyst-01", "analyst")
    assert inbox(client)["unread_count"] == 0
    assert store.get_incident("inc-001") == incident_before
    assert client.get("/api/v1/actions/act-001").json()["proposal"] == action_before


def test_new_arrivals_remain_unread_after_acknowledging_older_snapshot(client, clock):
    old = new_alert(client, 1)
    snapshot = [item["incident_id"] for item in inbox(client)["items"]]
    clock["now"] = NOW + timedelta(seconds=1)
    new = new_alert(client, 2)
    result = acknowledge(client, snapshot)
    assert result["unread_count"] == 1
    assert result["items"][0]["incident_id"] == new
    assert result["items"][0]["read"] is False
    assert next(item for item in result["items"] if item["incident_id"] == old)["read"] is True


def test_bounded_latest_thirty_and_validation(client, clock):
    for n in range(32):
        clock["now"] = NOW + timedelta(seconds=n)
        latest = new_alert(client, n)
    result = inbox(client)
    assert len(result["items"]) == result["unread_count"] == 30
    assert result["items"][0]["incident_id"] == latest
    assert not any(item["incident_id"] == "inc-001" for item in result["items"])
    assert client.post(PATH + "/read", json={"incident_ids": []}).status_code == 422
    assert client.post(PATH + "/read", json={"incident_ids": ["x"] * 31}).status_code == 422
    assert client.post(PATH + "/read", json={"incident_ids": ["inc-001"], "user_id": "admin-01"}).status_code == 422


def test_authentication_required_for_both_routes(client, app):
    app.dependency_overrides.pop(get_current_user, None)
    assert client.get(PATH).status_code == 401
    assert client.post(PATH + "/read", json={"incident_ids": ["inc-001"]}).status_code == 401


def test_upgrade_preserves_prior_incidents_and_accounts(empty_engine):
    migrate.upgrade(empty_engine, "0005")
    old_store = SqlStore(empty_engine, clock=lambda: NOW)
    seed_demo(old_store)
    before = old_store.get_incident("inc-001")
    assert "incident_notification_reads" not in inspect(empty_engine).get_table_names()
    migrate.upgrade(empty_engine)
    assert migrate.current_revision(empty_engine) == "0006"
    assert old_store.get_incident("inc-001") == before
    assert old_store.get_user("admin-01") is not None
    assert "incident_notification_reads" in inspect(empty_engine).get_table_names()
