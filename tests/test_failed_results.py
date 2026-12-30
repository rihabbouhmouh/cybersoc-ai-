"""A runner result that is failed or cancelled fails the incident and stores no proposal.

Runs on SQLite, and on PostgreSQL too when TEST_DATABASE_URL is set.
"""
import json
from pathlib import Path

import pytest

# Must come first: it skips this whole module when SQLAlchemy or Alembic are not installed.
from _backend_support import NOW, app, client, clock, db_kind, empty_engine, store, settings_for_tests  # noqa: F401
from backend.runner import MockRunner, RunOutcome  # noqa: E402
from contracts.models import InvestigationStatus  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"


def new_incident(store, n: int) -> str:
    from contracts.models import AlertEvent
    data = json.loads((EXAMPLES / "alert_event.json").read_text(encoding="utf-8"))
    data["event_id"], data["alert"]["external_id"] = f"evt-fix-{n}", f"ext-fix-{n}"
    return store.add_alert(AlertEvent.model_validate_json(json.dumps(data)))[1]


def run_job(store, runner, incident_id, key="key-fix-0001"):
    from backend.jobs import InvestigationService
    from contracts.models import InvestigationMode
    service = InvestigationService(store, runner, inline=True)
    try:
        return service.start(incident_id, key, InvestigationMode.hybrid_rag, None, "analyst-01", "corr-fix")
    finally:
        service.shutdown()


def event_types(store, incident_id):
    return [e.type for e in store.list_events(incident_id)]


@pytest.mark.parametrize("status", [InvestigationStatus.failed, InvestigationStatus.cancelled])
def test_a_failed_or_cancelled_result_fails_the_incident_and_stores_no_proposal(store, status):
    class GivesUp(MockRunner):
        def run(self, request, alerts, now, emit=lambda a, b: None):
            outcome = super().run(request, alerts, now, emit)  # has one evidence item and one proposal
            return RunOutcome(result=outcome.result.model_copy(update={"status": status}),
                              evidence=outcome.evidence, proposals=outcome.proposals)

    incident_id = new_incident(store, 8)
    job = run_job(store, GivesUp(), incident_id)
    assert job.status == status
    assert store.get_incident(incident_id).status.value == "failed"  # not "resolved" and not "awaiting_approval"
    assert event_types(store, incident_id)[-2:] == ["investigation.failed", "incident.status_changed"]
    failed = [e for e in store.list_events(incident_id) if e.type == "investigation.failed"][0]
    assert failed.payload["reason"] == "runner_error"
    assert "investigation.completed" not in event_types(store, incident_id)
    assert store.list_action_views(incident_id) == []  # nothing waits for approval
    audit = [a for a in store.list_audit(job.job_id) if a.event_type == "investigation.failed"][0]
    assert audit.details == {"reason": f"runner_reported_{status.value}", "proposals_discarded": 1}


def test_a_completed_result_is_unchanged_by_this_fix(store):
    incident_id = new_incident(store, 13)
    job = run_job(store, MockRunner(), incident_id)
    assert job.status == InvestigationStatus.completed
    assert store.get_incident(incident_id).status.value == "awaiting_approval"
    assert event_types(store, incident_id)[-2:] == ["investigation.completed", "incident.status_changed"]
