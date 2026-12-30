"""Investigation runner interface and a mock implementation.

Student 2's LangGraph graph plugs in here: implement `run`, call `emit(agent, message)` after each
agent step (it becomes a live event on the incident page), and return a RunOutcome.
Rules for a runner:
  * return normally, or raise: the service turns an exception into a failed job, and never
    sends the exception text to the browser
  * be finished within the job timeout (a runner that is too slow is abandoned and its late
    result is thrown away)
  * never execute actions: propose them, a human decides
"""
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Protocol

from contracts.models import (
    ActionProposal,
    ActionStatus,
    ActionType,
    AlertEvent,
    BlockIpParameters,
    Evidence,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
    Severity,
)

from .ids import new_id

StepEmitter = Callable[[str, str], None]  # (agent name, short message about the step)


def _ignore_steps(agent: str, message: str) -> None:
    return None


@dataclass
class RunOutcome:
    result: InvestigationResult
    evidence: list[Evidence]
    proposals: list[ActionProposal]


class InvalidRunnerOutput(ValueError):
    """A runner returned something the backend must not store. The text names the problem and the
    ids involved, never model output, so it is safe to write to the server log."""


TERMINAL_STATUSES = (
    InvestigationStatus.completed,
    # needs_review (agreed with Student 2 and Student 3, 2026-12-07): the investigation still
    # finished and still produced findings and proposals, it just has no calibrated confidence
    # score, so it is a final status too, not something still in progress.
    InvestigationStatus.needs_review,
    InvestigationStatus.failed,
    InvestigationStatus.cancelled,
)


def check_outcome(outcome: "RunOutcome", *, job_id: str, incident_id: str,
                  stored_evidence_ids: "set[str] | frozenset[str]" = frozenset()) -> "RunOutcome":
    """Checks what a runner returned against the job it was started for, and returns the version
    that may be stored. Raises InvalidRunnerOutput when it cannot be trusted. A runner is code written
    by someone else (Student 2's agents): the backend does not take its word for anything.

      * the result belongs to this job and this incident, and its status is final
      * evidence ids are unique, and every id the result or a proposal cites really exists
        (in this outcome, or already stored for this incident)
      * every proposal belongs to this incident, has a new unique action id, and is listed by the result
      * approval_required is forced to True and status to pending_approval: a runner cannot waive
        approval or hand in an action that is already "approved". (The approval hash is set by the store.)
    """
    result = outcome.result
    if result.investigation_id != job_id:
        raise InvalidRunnerOutput(f"result belongs to investigation {result.investigation_id!r}, expected {job_id!r}")
    if result.incident_id != incident_id:
        raise InvalidRunnerOutput(f"result belongs to incident {result.incident_id!r}, expected {incident_id!r}")
    if result.status not in TERMINAL_STATUSES:
        raise InvalidRunnerOutput(f"result status {result.status.value!r} is not a final status")

    evidence_ids = [e.evidence_id for e in outcome.evidence]
    if len(set(evidence_ids)) != len(evidence_ids):
        raise InvalidRunnerOutput("the same evidence id is returned twice")
    known = set(evidence_ids) | set(stored_evidence_ids)
    for cited in result.evidence_ids:
        if cited not in known:
            raise InvalidRunnerOutput(f"result cites unknown evidence id {cited!r}")

    action_ids = [p.action_id for p in outcome.proposals]
    if len(set(action_ids)) != len(action_ids):
        raise InvalidRunnerOutput("the same action id is proposed twice")
    if set(result.action_proposal_ids) != set(action_ids):
        raise InvalidRunnerOutput("result.action_proposal_ids does not match the returned proposals")
    safe: list[ActionProposal] = []
    for proposal in outcome.proposals:
        if proposal.incident_id != incident_id:
            raise InvalidRunnerOutput(
                f"proposal {proposal.action_id!r} belongs to incident {proposal.incident_id!r}, expected {incident_id!r}")
        for cited in proposal.evidence_ids:
            if cited not in known:
                raise InvalidRunnerOutput(f"proposal {proposal.action_id!r} cites unknown evidence id {cited!r}")
        safe.append(proposal.model_copy(update={
            "approval_required": True, "status": ActionStatus.pending_approval}))
    return RunOutcome(result=result, evidence=list(outcome.evidence), proposals=safe)


class InvestigationRunner(Protocol):
    def run(self, request: InvestigationRequest, alerts: list[AlertEvent], now: datetime,
            emit: StepEmitter = _ignore_steps) -> RunOutcome:
        ...


class MockRunner:
    """Deterministic fake analysis: three reported steps, one evidence item and, when an alert has a
    source IP, one proposal to block it for 30 minutes. It never executes anything.
    step_delay slows it down so the live page can be watched (0 in tests)."""

    def __init__(self, step_delay: float = 0.0):
        self.step_delay = step_delay

    def _pause(self) -> None:
        if self.step_delay > 0:
            time.sleep(self.step_delay)

    def run(self, request: InvestigationRequest, alerts: list[AlertEvent], now: datetime,
            emit: StepEmitter = _ignore_steps) -> RunOutcome:
        title = alerts[0].alert.title if alerts else "unknown alert"
        severity = alerts[0].alert.severity if alerts else Severity.medium

        self._pause()
        emit("triage", f"Severity classified as {severity.value}")

        evidence = Evidence(
            evidence_id=new_id("ev"), source_type="mitre", source_ref="T1110",
            text_excerpt="Brute Force technique", score=0.89, retrieved_at=now,
        )
        self._pause()
        emit("investigation", "Retrieved 1 evidence item (MITRE ATT&CK T1110)")

        proposals: list[ActionProposal] = []
        source = next((a for a in alerts if a.alert.source_ip is not None), None)
        if source is not None:
            proposals.append(ActionProposal(
                correlation_id=request.correlation_id, trace_id=request.trace_id,
                action_id=new_id("act"), incident_id=request.incident_id,
                action_type=ActionType.block_ip_temporarily,
                parameters=BlockIpParameters(ip=source.alert.source_ip, duration_minutes=30),
                reason=f"Mock analysis of: {title}"[:1000],
                evidence_ids=[evidence.evidence_id], risk_level=Severity.high,
                approval_required=True, expires_at=now + timedelta(hours=1),
            ))
        self._pause()
        emit("response", f"Proposed {len(proposals)} action(s), waiting for human approval")

        result = InvestigationResult(
            correlation_id=request.correlation_id, trace_id=request.trace_id,
            investigation_id=request.investigation_id, incident_id=request.incident_id,
            status=InvestigationStatus.completed, completed_at=now,
            classification="suspected_brute_force", severity=severity, confidence=0.86,
            summary=f"Mock investigation of: {title}"[:4000],
            evidence_ids=[evidence.evidence_id], model_id=request.model_id,
            action_proposal_ids=[p.action_id for p in proposals],
        )
        return RunOutcome(result=result, evidence=[evidence], proposals=proposals)
