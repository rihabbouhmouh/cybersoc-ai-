"""Investigation runner interface and a mock implementation.

Step 6 adds a runner that calls Student 2's LangGraph graph (run_incident) and
streams WebSocket events. The API and the store only depend on this interface.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol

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


@dataclass
class RunOutcome:
    result: InvestigationResult
    evidence: list[Evidence]
    proposals: list[ActionProposal]


class InvestigationRunner(Protocol):
    def run(self, request: InvestigationRequest, alerts: list[AlertEvent], now: datetime) -> RunOutcome:
        ...


class MockRunner:
    """Deterministic fake analysis: one evidence item and, when an alert has a source IP,
    one proposal to block it for 30 minutes. It never executes anything."""

    def run(self, request: InvestigationRequest, alerts: list[AlertEvent], now: datetime) -> RunOutcome:
        title = alerts[0].alert.title if alerts else "unknown alert"
        severity = alerts[0].alert.severity if alerts else Severity.medium
        evidence = Evidence(
            evidence_id=new_id("ev"), source_type="mitre", source_ref="T1110",
            text_excerpt="Brute Force technique", score=0.89, retrieved_at=now,
        )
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
