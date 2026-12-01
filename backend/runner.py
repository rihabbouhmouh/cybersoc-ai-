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
