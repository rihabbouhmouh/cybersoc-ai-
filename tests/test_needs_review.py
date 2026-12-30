"""needs_review: an investigation that finished with Qwen's provisional classification but no
calibrated confidence score (agreed with Student 2 and Student 3, 2026-12-07).

Covers:
  * store.complete_job stores proposals for a needs_review result exactly like a completed one
  * store.review_investigation: success, and its 404/409 refusals
  * the Security Gate: approval is refused (409 REVIEW_REQUIRED) until reviewed; rejection is
    always allowed; approval works once reviewed
  * POST /api/v1/investigations/{job_id}/review end to end, including role enforcement

Runs on SQLite, and on PostgreSQL too when TEST_DATABASE_URL is set.
"""
import json
from datetime import timedelta

import pytest

# Must come first: it skips this whole module when SQLAlchemy or Alembic are not installed.
from _backend_support import NOW, app, client, clock, db_kind, empty_engine, store  # noqa: F401
from backend import gate
from backend.auth import User, get_current_user
from backend.errors import ApiError
from backend.runner import RunOutcome
from contracts.models import (
    ActionDecision,
    ActionProposal,
    ActionStatus,
    ActionType,
    AlertEvent,
    BlockIpParameters,
    DecisionType,
    Evidence,
    IncidentStatus,
    InvestigationResult,
    InvestigationStatus,
    Severity,
)

EXAMPLES = (__import__("pathlib").Path(__file__).resolve().parents[1] / "contracts" / "examples")


def new_incident(store, n: int) -> str:
    data = json.loads((EXAMPLES / "alert_event.json").read_text(encoding="utf-8"))
    data["event_id"], data["alert"]["external_id"] = f"evt-nr-{n}", f"ext-nr-{n}"
    return store.add_alert(AlertEvent.model_validate_json(json.dumps(data)))[1]


def start_needs_review_job(store, n: int, with_proposal: bool = True):
    """Creates an incident, runs its investigation to completion with status=needs_review and
    confidence=None, and returns (incident_id, job, action_id_or_None)."""
    incident_id = new_incident(store, n)
    key = f"key-nr-{n:04d}"
    job, request = store.create_job(incident_id, key, __import__("contracts.models", fromlist=["InvestigationMode"]).InvestigationMode.hybrid_rag,
                                    None, "analyst-01", f"corr-nr-{n}")
    assert request is not None
    store.mark_running(job.job_id, request.correlation_id)

    evidence = Evidence(evidence_id=f"ev-nr-{n}", source_type="mitre", source_ref="T1110",
                        text_excerpt="Brute Force technique", score=0.6, retrieved_at=NOW)
    proposals = []
    action_id = None
    if with_proposal:
        action_id = f"act-nr-{n}"
        proposals.append(ActionProposal(
            correlation_id=request.correlation_id, trace_id=request.trace_id,
            action_id=action_id, incident_id=incident_id,
            action_type=ActionType.block_ip_temporarily,
            parameters=BlockIpParameters(ip="203.0.113.10", duration_minutes=30),
            reason="Provisional classification pending analyst review", evidence_ids=[evidence.evidence_id],
            risk_level=Severity.high, approval_required=True, expires_at=NOW + timedelta(hours=1)))

    result = InvestigationResult(
        correlation_id=request.correlation_id, trace_id=request.trace_id,
        investigation_id=job.job_id, incident_id=incident_id,
        status=InvestigationStatus.needs_review, completed_at=NOW,
        classification="suspected_brute_force", severity=Severity.high, confidence=None,
        summary="Provisional: Qwen classification, no calibrated confidence source yet.",
        evidence_ids=[evidence.evidence_id], model_id="qwen-2.5-mock",
        action_proposal_ids=[p.action_id for p in proposals])
    outcome = RunOutcome(result=result, evidence=[evidence], proposals=proposals)
    finished = store.complete_job(job.job_id, outcome, request.correlation_id)
    assert finished is True
    return incident_id, store.get_job(job.job_id), action_id


# --------------------------------------------------------------------------- #
# store.complete_job with a needs_review outcome
# --------------------------------------------------------------------------- #
def test_needs_review_result_keeps_confidence_null_and_stores_its_proposal(store):
    incident_id, job, action_id = start_needs_review_job(store, 1)
    assert job.status == InvestigationStatus.needs_review
    assert job.result.confidence is None
    assert job.result.classification == "suspected_brute_force"
    assert job.reviewed_at is None and job.reviewed_by is None

    proposal = store.get_proposal(action_id)
    assert proposal is not None and proposal.status == ActionStatus.pending_approval
    assert store.get_incident(incident_id).status == IncidentStatus.awaiting_approval


def test_needs_review_with_no_proposal_resolves_the_incident_like_completed_does(store):
    incident_id, job, action_id = start_needs_review_job(store, 2, with_proposal=False)
    assert job.status == InvestigationStatus.needs_review
    assert action_id is None
    assert store.get_incident(incident_id).status == IncidentStatus.resolved


# --------------------------------------------------------------------------- #
# store.review_investigation
# --------------------------------------------------------------------------- #
def test_review_investigation_succeeds_once_and_is_audited_and_live(store):
    incident_id, job, _ = start_needs_review_job(store, 3)
    reviewed = store.review_investigation(job.job_id, "analyst-02", "corr-nr-3-review", note="looks right")
    assert reviewed.reviewed_by == "analyst-02"
    assert reviewed.reviewed_at is not None

    again = store.get_job(job.job_id)
    assert again.reviewed_by == "analyst-02" and again.reviewed_at is not None

    audited = [a for a in store.list_audit(job.job_id) if a.event_type == "investigation.reviewed"]
    assert len(audited) == 1 and audited[0].actor == "analyst-02" and audited[0].details == {"note": "looks right"}

    live = [e for e in store.list_events(incident_id) if e.type == "investigation.reviewed"]
    assert live and live[0].payload == {"investigation_id": job.job_id, "reviewed_by": "analyst-02"}


def test_review_investigation_404_for_unknown_job(store):
    with pytest.raises(ApiError) as excinfo:
        store.review_investigation("inv-does-not-exist", "analyst-01", "corr-404")
    assert excinfo.value.status_code == 404


def test_review_investigation_409_when_not_needs_review(store):
    # The demo-seeded investigation is a normal `completed` job (seed_demo), nothing to review.
    incident = store.get_incident("inc-001")
    job_id = incident.current_investigation_id
    assert job_id is not None and store.get_job(job_id).status == InvestigationStatus.completed
    with pytest.raises(ApiError) as excinfo:
        store.review_investigation(job_id, "analyst-01", "corr-409a")
    assert excinfo.value.status_code == 409


def test_review_investigation_409_when_already_reviewed(store):
    _, job, _ = start_needs_review_job(store, 4)
    store.review_investigation(job.job_id, "analyst-01", "corr-nr-4-review")
    with pytest.raises(ApiError) as excinfo:
        store.review_investigation(job.job_id, "analyst-02", "corr-nr-4-review-again")
    assert excinfo.value.status_code == 409


# --------------------------------------------------------------------------- #
# Security Gate: approval blocked, rejection always allowed, unblocked after review
# --------------------------------------------------------------------------- #
def decision(action_id, approved_by, decision_id, proposal_hash, decision_type):
    # decided_at is always overwritten with the server's clock (gate.decide); any value passes here.
    return ActionDecision(correlation_id=f"corr-{decision_id}", action_id=action_id, decision=decision_type,
                          approved_by=approved_by, decision_id=decision_id, proposal_hash=proposal_hash,
                          decided_at=NOW)


def test_gate_refuses_approval_while_unreviewed_but_allows_rejection(store):
    _, job, action_id = start_needs_review_job(store, 5)
    proposal_hash = store.get_proposal(action_id).proposal_hash
    user = User(id="analyst-01", role="analyst")

    with pytest.raises(ApiError) as excinfo:
        gate.decide(store, action_id, decision(action_id, "analyst-01", "dec-nr-5-approve", proposal_hash,
                                               DecisionType.approved), user, "corr-nr-5-approve")
    assert excinfo.value.status_code == 409 and excinfo.value.code.value == "REVIEW_REQUIRED"
    assert excinfo.value.details == {"investigation_id": job.job_id}
    # still pending: the refused approval did not change the proposal's status
    assert store.get_proposal(action_id).status == ActionStatus.pending_approval

    refused = [a for a in store.list_audit(action_id) if a.event_type == "action.decision.refused"]
    assert refused and refused[0].details == {"reason": "REVIEW_REQUIRED"}


def test_gate_allows_rejection_of_a_needs_review_action_without_any_review(store):
    _, job, action_id = start_needs_review_job(store, 6)
    proposal_hash = store.get_proposal(action_id).proposal_hash
    user = User(id="analyst-01", role="analyst")

    stored = gate.decide(store, action_id, decision(action_id, "analyst-01", "dec-nr-6-reject", proposal_hash,
                                                     DecisionType.rejected), user, "corr-nr-6-reject")
    assert stored.decision == DecisionType.rejected
    assert store.get_proposal(action_id).status == ActionStatus.rejected


def test_gate_allows_approval_once_the_investigation_is_reviewed(store):
    _, job, action_id = start_needs_review_job(store, 7)
    store.review_investigation(job.job_id, "analyst-02", "corr-nr-7-review")
    proposal_hash = store.get_proposal(action_id).proposal_hash
    user = User(id="analyst-01", role="analyst")

    stored = gate.decide(store, action_id, decision(action_id, "analyst-01", "dec-nr-7-approve", proposal_hash,
                                                     DecisionType.approved), user, "corr-nr-7-approve")
    assert stored.decision == DecisionType.approved
    assert store.get_proposal(action_id).status == ActionStatus.approved


# --------------------------------------------------------------------------- #
# POST /api/v1/investigations/{job_id}/review
# --------------------------------------------------------------------------- #
def test_review_route_clears_the_block_end_to_end(client, store):
    _, job, action_id = start_needs_review_job(store, 8)

    r = client.post(f"/api/v1/investigations/{job.job_id}/review", json={"correlation_id": "corr-nr-8-review"})
    assert r.status_code == 200
    body = r.json()
    assert body["reviewed_by"] == "analyst-01" and body["reviewed_at"] is not None

    proposal_hash = store.get_proposal(action_id).proposal_hash
    decide_body = {"correlation_id": "corr-nr-8-approve", "action_id": action_id,
                  "decision": "approved", "approved_by": "analyst-01", "decided_at": NOW.isoformat(),
                  "decision_id": "dec-nr-8-approve", "proposal_hash": proposal_hash}
    approve = client.post(f"/api/v1/actions/{action_id}/decisions", json=decide_body)
    assert approve.status_code in (200, 202) and approve.json()["decision"] == "approved"


def test_review_route_404_for_unknown_job(client):
    r = client.post("/api/v1/investigations/inv-does-not-exist/review", json={"correlation_id": "corr-404"})
    assert r.status_code == 404


def test_review_route_409_when_investigation_is_not_needs_review(client, store):
    incident = store.get_incident("inc-001")
    r = client.post(f"/api/v1/investigations/{incident.current_investigation_id}/review",
                    json={"correlation_id": "corr-409b"})
    assert r.status_code == 409


def test_review_route_is_forbidden_for_viewers(client, app, store):
    _, job, _ = start_needs_review_job(store, 9)
    app.dependency_overrides[get_current_user] = lambda: User(id="viewer-01", role="viewer")
    try:
        r = client.post(f"/api/v1/investigations/{job.job_id}/review", json={"correlation_id": "corr-403"})
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    assert r.status_code == 403
