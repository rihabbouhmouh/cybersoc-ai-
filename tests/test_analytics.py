"""Analytics count the whole UTC cohort, not the paginated incident list."""
import json
from datetime import timedelta

from _backend_support import NOW, ROOT, app, client, clock, db_kind, empty_engine, store  # noqa: F401
from backend.auth import User, get_current_user
from backend.db import models as m
from contracts.models import IncidentStatus

PATH = "/api/v1/statistics/overview"


def overview(client, period="30d"):
    response = client.get(PATH, params={"period": period})
    assert response.status_code == 200, response.text
    return response.json()


def counts(items):
    return {item["key"]: item["count"] for item in items}


def alert(client, n):
    payload = json.loads((ROOT / "contracts/examples/alert_event.json").read_text())
    payload["event_id"] = f"evt-analytics-{n}"
    payload["alert"]["external_id"] = f"analytics-{n}"
    response = client.post("/api/v1/alerts", json=payload)
    assert response.status_code == 202, response.text
    return response.json()["incident_id"]


def test_counts_full_cohort_and_calendar_boundaries(client, clock):
    clock["now"] = NOW - timedelta(days=40)
    alert(client, 0)
    clock["now"] = NOW.replace(hour=0) - timedelta(days=6)
    alert(client, 1)
    clock["now"] = NOW
    for n in range(2, 24):
        alert(client, n)
    clock["now"] = NOW + timedelta(days=1)
    alert(client, 24)
    clock["now"] = NOW
    result = overview(client, "7d")
    assert result["total_incidents"] == 24
    assert result["active_incidents"] == 24
    assert result["high_critical"] == 24
    assert len(result["recent_incidents"]) == 5
    assert len(result["trend"]) == 7
    assert result["trend"][0]["count"] == 1
    assert result["trend"][-1]["count"] == 23
    assert sum(counts(result["by_status"]).values()) == 24
    assert sum(counts(result["by_severity"]).values()) == 24
    monthly = overview(client, "12mo")
    assert len(monthly["trend"]) == 12
    assert monthly["total_incidents"] == 25
    assert sum(counts(monthly["trend"]).values()) == 25


def test_review_classification_and_measured_duration(client, store, clock):
    with store.session() as session:
        job = session.get(m.JobRow, "inv-001")
        job.status = "needs_review"
        job.created_at = NOW - timedelta(minutes=2)
        payload = dict(job.payload)
        payload["status"] = "needs_review"
        payload["result"] = dict(payload["result"], status="needs_review", confidence=None)
        job.payload = payload
    result = overview(client)
    assert result["review_pending"] == 1
    assert result["by_classification"] == [
        {"classification": "suspected_brute_force", "count": 1, "provisional_count": 1}
    ]
    assert result["investigation_duration"] == {"samples": 1, "average_seconds": 60.0}
    assert result["resolution_duration"] == {"samples": 0, "average_seconds": None}
    clock["now"] = NOW + timedelta(minutes=5)
    with store.session() as session:
        job = session.get(m.JobRow, "inv-001")
        job.reviewed_at = clock["now"]
        job.reviewed_by = "analyst-01"
    store.update_incident("inc-001", status=IncidentStatus.resolved)
    store.emit("inc-001", "incident.status_changed", {"status": "resolved"}, "corr-analytics")
    result = overview(client)
    assert result["review_pending"] == 0
    assert result["resolved_or_closed"] == 1
    assert result["by_classification"][0]["provisional_count"] == 1
    assert result["resolution_duration"] == {"samples": 1, "average_seconds": 600.0}


def test_expiry_is_read_only_and_old_fixture_duration_excluded(client, store, clock):
    assert overview(client)["investigation_duration"]["samples"] == 0
    clock["now"] = NOW + timedelta(hours=2)
    result = overview(client)
    assert counts(result["actions_by_status"])["expired"] == 1
    assert counts(result["actions_by_status"])["pending_approval"] == 0
    with store.session() as session:
        assert session.get(m.ProposalRow, "act-001").status == "pending_approval"


def test_empty_period_and_auth(client, app, clock):
    clock["now"] = NOW + timedelta(days=60)
    result = overview(client)
    assert result["total_incidents"] == 0
    assert sum(counts(result["trend"]).values()) == 0
    assert result["recent_incidents"] == []
    assert result["by_classification"] == []
    assert client.get(PATH, params={"period": "invalid"}).status_code == 422
    app.dependency_overrides[get_current_user] = lambda: User(id="viewer-01", role="viewer")
    assert client.get(PATH).status_code == 200
    app.dependency_overrides.pop(get_current_user)
    assert client.get(PATH).status_code == 401


def test_recorded_decision_and_sandbox_execution(client, clock):
    body = json.loads((ROOT / "contracts/examples/action_decision.json").read_text())
    body["proposal_hash"] = client.get("/api/v1/actions/act-001").json()["proposal"]["proposal_hash"]
    clock["now"] = NOW + timedelta(minutes=2)
    response = client.post("/api/v1/actions/act-001/decisions", json=body)
    assert response.status_code == 202, response.text
    result = overview(client)
    assert result["total_incidents"] == 1
    assert result["resolved_or_closed"] == 1
    assert counts(result["actions_by_status"])["succeeded"] == 1
    assert counts(result["decisions"])["approved"] == 1
    assert counts(result["sandbox_executions"])["succeeded"] == 1
    assert result["resolution_duration"] == {"samples": 1, "average_seconds": 420.0}
