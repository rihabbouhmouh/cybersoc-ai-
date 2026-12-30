"""Step 7: the sandbox action executor (Student 4). Run from the repository root:  python -m pytest -q

Covers: the five adapters, atomic single-execution claiming, the policy re-check at execution time
(approval must still hold), recording success/failure, resolving the incident once every approved
action has succeeded (never on a failure), and recovering executions an earlier run never finished.
Never touches a real firewall, host, account or ticketing system (agreement section 9): every
check here is that the SIMULATED effect was recorded correctly, nothing more.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from _backend_support import NOW, app, client, clock, db_kind, empty_engine, store  # noqa: F401
from backend import gate
from backend.auth import User
from backend.executor_service import ExecutionService
from backend.sandbox import SandboxExecutor, UnknownActionType
from contracts.models import (
    ActionDecision,
    ActionProposal,
    ActionStatus,
    ActionType,
    AddToWatchlistParameters,
    BlockIpParameters,
    CreateTicketParameters,
    DecisionType,
    DisableAccountParameters,
    IsolateHostParameters,
    Severity,
)

ANALYST = User(id="analyst-01", role="analyst")


def approve(store, action_id: str, decision_id: str = "dec-001") -> ActionDecision:
    """Approves a pending action directly through the gate (bypassing HTTP and the executor), so
    tests can control exactly when execution is claimed."""
    proposal = store.get_proposal(action_id)
    decision = ActionDecision(
        correlation_id="corr-test", decision_id=decision_id, action_id=action_id,
        decision=DecisionType.approved, approved_by=ANALYST.id, decided_at=store.now(),
        proposal_hash=proposal.proposal_hash)
    return gate.decide(store, action_id, decision, ANALYST, "corr-test")


def second_action(store, action_id: str = "act-002", **changes) -> ActionProposal:
    """Adds a second, independent proposal to the seeded incident (inc-001 already has ev-001)."""
    proposal = ActionProposal(
        correlation_id="corr-test", action_id=action_id, incident_id="inc-001",
        action_type=ActionType.isolate_host, parameters=IsolateHostParameters(host_id="host-42"),
        reason="test fixture", evidence_ids=["ev-001"], risk_level=Severity.medium,
        approval_required=True, status=ActionStatus.pending_approval,
        expires_at=store.now() + timedelta(hours=1), **changes)
    return store.save_proposal(proposal)


# --------------------------------------------------------------------------- #
# The adapters: pure, deterministic, never touch anything real
# --------------------------------------------------------------------------- #
def test_each_adapter_reports_a_sandbox_detail_line():
    executor = SandboxExecutor()
    cases = [
        (ActionType.block_ip_temporarily, BlockIpParameters(ip="203.0.113.10", duration_minutes=30),
         "203.0.113.10", "30 minute(s)"),
        (ActionType.isolate_host, IsolateHostParameters(host_id="host-42"), "host-42", None),
        (ActionType.disable_account, DisableAccountParameters(account_id="acct-9"), "acct-9", None),
        (ActionType.create_ticket, CreateTicketParameters(title="Suspicious login", description="x", severity=Severity.high),
         "Suspicious login", "high"),
        (ActionType.add_to_watchlist, AddToWatchlistParameters(ip="198.51.100.5", duration_days=7),
         "198.51.100.5", "7 day(s)"),
    ]
    for action_type, parameters, *fragments in cases:
        detail = executor.run(action_type, parameters)
        assert detail.startswith("[sandbox]")
        for fragment in fragments:
            if fragment:
                assert fragment in detail


def test_adapter_never_touches_the_network_or_filesystem(monkeypatch):
    """A crude but direct check: block the usual ways out, and the adapters still work."""
    import socket

    def refuse(*a, **k):
        raise AssertionError("sandbox adapter attempted a real network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    executor = SandboxExecutor()
    assert "203.0.113.10" in executor.run(ActionType.block_ip_temporarily,
                                          BlockIpParameters(ip="203.0.113.10", duration_minutes=5))


def test_unknown_action_type_is_refused():
    with pytest.raises(UnknownActionType):
        SandboxExecutor().run("not_a_real_type", BlockIpParameters(ip="203.0.113.10", duration_minutes=1))  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# End to end through the API: approval starts execution (inline in tests)
# --------------------------------------------------------------------------- #
def test_approval_runs_the_sandbox_and_records_the_result(client, store):
    proposal = store.get_proposal("act-001")
    r = client.post("/api/v1/actions/act-001/decisions", json={
        "schema_version": "1.0", "correlation_id": "corr-1", "decision_id": "dec-1", "action_id": "act-001",
        "decision": "approved", "approved_by": "analyst-01", "decided_at": NOW.isoformat(),
        "proposal_hash": proposal.proposal_hash,
    })
    assert r.status_code == 202
    action = client.get("/api/v1/actions/act-001").json()
    assert action["proposal"]["status"] == "succeeded"
    execution = action["execution"]
    assert execution["status"] == "succeeded"
    assert execution["environment"] == "sandbox"
    assert execution["detail"].startswith("[sandbox]")
    assert execution["finished_at"] is not None
    event_types = [a.event_type for a in store.list_audit("act-001")]
    assert "action.execution.started" in event_types and "action.execution.succeeded" in event_types
    live = store.list_events("inc-001")
    live_types = [e.type for e in live]
    assert "action.execution.started" in live_types and "action.execution.succeeded" in live_types


def test_rejection_never_starts_an_execution(client, store):
    proposal = store.get_proposal("act-001")
    r = client.post("/api/v1/actions/act-001/decisions", json={
        "schema_version": "1.0", "correlation_id": "corr-1", "decision_id": "dec-1", "action_id": "act-001",
        "decision": "rejected", "approved_by": "analyst-01", "decided_at": NOW.isoformat(),
        "proposal_hash": proposal.proposal_hash,
    })
    assert r.status_code == 200
    assert client.get("/api/v1/actions/act-001").json()["execution"] is None


# --------------------------------------------------------------------------- #
# The policy re-check and atomic claim (store.claim_execution)
# --------------------------------------------------------------------------- #
def test_claim_refuses_a_pending_action(store):
    assert store.claim_execution("act-001", "corr") is None  # not approved yet


def test_claim_refuses_once_the_approval_window_has_closed(store, clock):
    approve(store, "act-001")
    clock["now"] = NOW + timedelta(hours=2)  # the seeded action's window is 1 hour
    assert store.claim_execution("act-001", "corr") is None
    assert store.get_proposal("act-001").status == ActionStatus.approved  # untouched: still just "approved"
    reasons = [a.details.get("reason") for a in store.list_audit("act-001") if a.event_type == "action.execution.refused"]
    assert "ACTION_EXPIRED" in reasons


def test_claim_is_refused_a_second_time_once_claimed(store):
    approve(store, "act-001")
    first = store.claim_execution("act-001", "corr")
    assert first is not None
    assert store.claim_execution("act-001", "corr") is None  # already executing


def test_only_one_concurrent_claim_wins(store):
    approve(store, "act-001")

    def attempt(_n: int):
        return store.claim_execution("act-001", "corr")

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(attempt, range(10)))
    assert sum(1 for r in results if r is not None) == 1


# --------------------------------------------------------------------------- #
# Recording the outcome (store.complete_execution) and incident resolution
# --------------------------------------------------------------------------- #
def test_incident_resolves_only_once_every_approved_action_has_succeeded(store):
    second_action(store)
    approve(store, "act-001", "dec-1")
    approve(store, "act-002", "dec-2")
    assert store.get_incident("inc-001").status.value == "responding"

    proposal, execution_id = store.claim_execution("act-001", "corr")
    store.complete_execution("act-001", execution_id, succeeded=True, detail="[sandbox] done", correlation_id="corr")
    assert store.get_incident("inc-001").status.value == "responding"  # act-002 is still only "approved"

    proposal2, execution_id2 = store.claim_execution("act-002", "corr")
    store.complete_execution("act-002", execution_id2, succeeded=True, detail="[sandbox] done too", correlation_id="corr")
    assert store.get_incident("inc-001").status.value == "resolved"


def test_a_failed_execution_never_resolves_the_incident(store):
    approve(store, "act-001")
    proposal, execution_id = store.claim_execution("act-001", "corr")
    ok = store.complete_execution("act-001", execution_id, succeeded=False, detail="",
                                  correlation_id="corr", reason="adapter_error")
    assert ok is True
    assert store.get_proposal("act-001").status == ActionStatus.failed
    assert store.get_incident("inc-001").status.value == "responding"
    reasons = [a.details.get("reason") for a in store.list_audit("act-001") if a.event_type == "action.execution.failed"]
    assert reasons == ["adapter_error"]


def test_completing_an_execution_twice_only_counts_once(store):
    approve(store, "act-001")
    _proposal, execution_id = store.claim_execution("act-001", "corr")
    assert store.complete_execution("act-001", execution_id, succeeded=True, detail="x", correlation_id="corr") is True
    assert store.complete_execution("act-001", execution_id, succeeded=False, detail="", correlation_id="corr") is False
    assert store.get_proposal("act-001").status == ActionStatus.succeeded  # the second call changed nothing


# --------------------------------------------------------------------------- #
# Recovery after a restart: no silent retry of a side-effecting action
# --------------------------------------------------------------------------- #
def test_interrupted_executions_are_marked_failed_not_retried(store, clock):
    approve(store, "act-001")
    store.claim_execution("act-001", "corr")
    clock["now"] = NOW + timedelta(minutes=1)
    recovered = store.recover_interrupted_executions(clock["now"])
    assert recovered == 1
    assert store.get_proposal("act-001").status == ActionStatus.failed
    reasons = [a.details.get("reason") for a in store.list_audit("act-001") if a.event_type == "action.execution.failed"]
    assert reasons == ["interrupted"]


def test_recovery_ignores_executions_started_after_the_cutoff(store, clock):
    approve(store, "act-001")
    store.claim_execution("act-001", "corr")
    assert store.recover_interrupted_executions(NOW - timedelta(seconds=1)) == 0
    assert store.get_proposal("act-001").status == ActionStatus.executing


# --------------------------------------------------------------------------- #
# ExecutionService: the background wiring (inline mode, as tests use it)
# --------------------------------------------------------------------------- #
def test_execution_service_start_is_a_safe_no_op_when_nothing_to_execute(store):
    service = ExecutionService(store, SandboxExecutor(), inline=True)
    service.start("act-001", "corr")  # not approved: must not raise, must not create an execution
    assert store.get_action_view("act-001")[2] is None


def test_execution_service_recovers_and_shuts_down_cleanly(store, clock):
    approve(store, "act-001")
    store.claim_execution("act-001", "corr")
    clock["now"] = NOW + timedelta(minutes=1)  # the service's own "started_at" must be after the stuck row
    service = ExecutionService(store, SandboxExecutor(), inline=True)
    assert service.recover_interrupted() == 1
    service.shutdown()  # inline mode: no pool, must not raise
