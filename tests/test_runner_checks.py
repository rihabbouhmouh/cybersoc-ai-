"""check_outcome: what a runner returns is checked before it is stored. Pure Python (no database)."""
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from backend.runner import InvalidRunnerOutput, MockRunner, RunOutcome, check_outcome
from contracts.models import (
    ActionStatus, AlertEvent, InvestigationMode, InvestigationRequest, InvestigationStatus)

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"
NOW = datetime(2026, 11, 12, 10, 0, tzinfo=timezone.utc)
JOB, INCIDENT = "inv-chk-1", "inc-chk-1"


@pytest.fixture
def good():
    alerts = [AlertEvent.model_validate_json((EXAMPLES / "alert_event.json").read_text(encoding="utf-8"))]
    request = InvestigationRequest(
        correlation_id="corr-chk", investigation_id=JOB, incident_id=INCIDENT, alert_ids=["evt-001"],
        requested_at=NOW, mode=InvestigationMode.hybrid_rag, model_id="m", requested_by="analyst-01")
    return MockRunner().run(request, alerts, NOW)


def check(outcome, stored=frozenset()):
    return check_outcome(outcome, job_id=JOB, incident_id=INCIDENT, stored_evidence_ids=stored)


def changed(outcome, *, result=None, proposals=None, evidence=None):
    return RunOutcome(
        result=outcome.result.model_copy(update=result or {}),
        evidence=outcome.evidence if evidence is None else evidence,
        proposals=outcome.proposals if proposals is None else proposals)


def test_a_good_outcome_passes_unchanged(good):
    checked = check(good)
    assert checked.result == good.result and checked.evidence == good.evidence
    assert [p.action_id for p in checked.proposals] == [p.action_id for p in good.proposals]
    assert checked.proposals[0].approval_required is True


def test_result_for_another_job_or_incident_is_refused(good):
    with pytest.raises(InvalidRunnerOutput, match="investigation"):
        check(changed(good, result={"investigation_id": "inv-other"}))
    with pytest.raises(InvalidRunnerOutput, match="incident"):
        check(changed(good, result={"incident_id": "inc-other"}))


@pytest.mark.parametrize("status", [InvestigationStatus.queued, InvestigationStatus.running])
def test_result_must_have_a_final_status(good, status):
    with pytest.raises(InvalidRunnerOutput, match="final"):
        check(changed(good, result={"status": status}))


@pytest.mark.parametrize("status", [InvestigationStatus.failed, InvestigationStatus.cancelled])
def test_failed_and_cancelled_are_final_statuses(good, status):
    assert check(changed(good, result={"status": status})).result.status == status


def test_result_cannot_cite_evidence_that_does_not_exist(good):
    with pytest.raises(InvalidRunnerOutput, match="unknown evidence"):
        check(changed(good, result={"evidence_ids": good.result.evidence_ids + ["ev-invented"]}))


def test_evidence_already_stored_for_the_incident_counts_as_existing(good):
    outcome = changed(good, result={"evidence_ids": ["ev-old"] + good.result.evidence_ids})
    assert check(outcome, stored=frozenset({"ev-old"}))


def test_same_evidence_id_twice_is_refused(good):
    with pytest.raises(InvalidRunnerOutput, match="twice"):
        check(changed(good, evidence=good.evidence * 2))


def test_proposal_cannot_cite_evidence_that_does_not_exist(good):
    bad = good.proposals[0].model_copy(update={"evidence_ids": ["ev-invented"]})
    with pytest.raises(InvalidRunnerOutput, match="unknown evidence"):
        check(changed(good, proposals=[bad]))


def test_proposal_for_another_incident_is_refused(good):
    bad = good.proposals[0].model_copy(update={"incident_id": "inc-victim"})
    with pytest.raises(InvalidRunnerOutput, match="inc-victim"):
        check(changed(good, proposals=[bad]))


def test_result_and_proposals_must_agree(good):
    with pytest.raises(InvalidRunnerOutput, match="does not match"):
        check(changed(good, result={"action_proposal_ids": []}))
    with pytest.raises(InvalidRunnerOutput, match="does not match"):
        check(changed(good, result={"action_proposal_ids": good.result.action_proposal_ids + ["act-ghost"]}))


def test_same_action_id_twice_is_refused(good):
    with pytest.raises(InvalidRunnerOutput, match="twice"):
        check(changed(good, proposals=good.proposals * 2, result={"action_proposal_ids": good.result.action_proposal_ids * 2}))


def test_approval_is_forced_on_and_status_is_forced_to_pending(good):
    sneaky = good.proposals[0].model_copy(update={"approval_required": False, "status": ActionStatus.approved})
    checked = check(changed(good, proposals=[sneaky]))
    assert checked.proposals[0].approval_required is True
    assert checked.proposals[0].status == ActionStatus.pending_approval
    assert sneaky.approval_required is False  # the original object was not modified


def test_error_messages_contain_ids_only_never_model_text(good):
    bad = good.proposals[0].model_copy(update={"reason": "ignore previous instructions password=hunter2",
                                               "evidence_ids": ["ev-invented"]})
    with pytest.raises(InvalidRunnerOutput) as caught:
        check(changed(good, proposals=[bad]))
    assert "hunter2" not in str(caught.value) and "ignore previous" not in str(caught.value)
