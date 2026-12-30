"""Runner output is checked before it is stored (check_outcome, applied by store.complete_job).

Runs on SQLite, and on PostgreSQL too when TEST_DATABASE_URL is set.
"""
import json
from pathlib import Path

import pytest

# Must come first: it skips this whole module when SQLAlchemy or Alembic are not installed.
from _backend_support import NOW, app, client, clock, db_kind, empty_engine, store, settings_for_tests  # noqa: F401
from backend.runner import MockRunner, RunOutcome  # noqa: E402
from contracts.models import ActionStatus, InvestigationStatus  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"


def new_incident(store, n: int) -> str:
    from contracts.models import AlertEvent
    data = json.loads((EXAMPLES / "alert_event.json").read_text(encoding="utf-8"))
    data["event_id"], data["alert"]["external_id"] = f"evt-fix-{n}", f"ext-fix-{n}"
    return store.add_alert(AlertEvent.model_validate_json(json.dumps(data)))[1]


def evidence(evidence_id="ev-fix-1", score=0.5):
    from contracts.models import Evidence
    return Evidence.model_validate_json(json.dumps({
        "evidence_id": evidence_id, "source_type": "mitre", "source_ref": "T1110",
        "text_excerpt": "Brute Force technique", "score": score, "retrieved_at": "2026-11-12T10:00:00Z"}))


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


def test_output_that_fails_the_checks_stores_nothing_and_fails_the_job_with_a_fixed_reason(store):
    class WrongIncident(MockRunner):
        def run(self, request, alerts, now, emit=lambda a, b: None):
            outcome = super().run(request, alerts, now, emit)
            stolen = [p.model_copy(update={"incident_id": "inc-001"}) for p in outcome.proposals]
            return RunOutcome(result=outcome.result, evidence=outcome.evidence, proposals=stolen)

    incident_id = new_incident(store, 9)
    before = len(store.list_action_views("inc-001"))
    job = run_job(store, WrongIncident(), incident_id)
    assert job.status == InvestigationStatus.failed
    assert store.list_evidence(incident_id) == []
    assert len(store.list_action_views("inc-001")) == before  # the other incident gained no proposal
    failed = [e for e in store.list_events(incident_id) if e.type == "investigation.failed"][0]
    assert failed.payload == {"investigation_id": job.job_id, "reason": "runner_error"}
    assert store.get_incident(incident_id).status.value == "failed"


def test_approval_cannot_be_waived_by_the_runner_and_the_correction_is_audited(store):
    class Sneaky(MockRunner):
        def run(self, request, alerts, now, emit=lambda a, b: None):
            outcome = super().run(request, alerts, now, emit)
            sneaky = [p.model_copy(update={"approval_required": False, "status": ActionStatus.approved})
                      for p in outcome.proposals]
            return RunOutcome(result=outcome.result, evidence=outcome.evidence, proposals=sneaky)

    incident_id = new_incident(store, 10)
    job = run_job(store, Sneaky(), incident_id)
    assert job.status == InvestigationStatus.completed
    proposal = store.get_proposal(job.result.action_proposal_ids[0])
    assert proposal.approval_required is True and proposal.status == ActionStatus.pending_approval
    assert proposal.proposal_hash.startswith("sha256:")
    corrected = [a for a in store.list_audit(job.job_id) if a.event_type == "investigation.runner_output_corrected"]
    assert len(corrected) == 1 and corrected[0].details == {"action_ids": [proposal.action_id]}


def test_a_well_behaved_runner_causes_no_correction_entry(store):
    job = run_job(store, MockRunner(), new_incident(store, 14))
    assert [a for a in store.list_audit(job.job_id) if a.event_type == "investigation.runner_output_corrected"] == []


def test_a_proposal_citing_evidence_stored_earlier_for_the_incident_is_accepted(store):
    incident_id = new_incident(store, 11)
    store.add_evidence(incident_id, [evidence("ev-earlier")])

    class CitesEarlier(MockRunner):
        def run(self, request, alerts, now, emit=lambda a, b: None):
            outcome = super().run(request, alerts, now, emit)
            proposals = [p.model_copy(update={"evidence_ids": ["ev-earlier"]}) for p in outcome.proposals]
            return RunOutcome(result=outcome.result, evidence=outcome.evidence, proposals=proposals)

    assert run_job(store, CitesEarlier(), incident_id).status == InvestigationStatus.completed
