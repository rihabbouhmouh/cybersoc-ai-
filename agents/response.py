
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from pydantic import ValidationError

from agents.state import IncidentState
from contracts.models import ActionProposal


def response_agent(state: IncidentState) -> dict:
    """Generate validated action proposals requiring human approval."""

    severity = state.get("severity", "informational")
    incident_id = state.get("incident_id")
    correlation_id = state.get("correlation_id")
    trace_id = state.get("trace_id")
    evidence_ids = state.get("evidence_ids") or []

    # Low and informational incidents do not generate proposals.
    if severity not in ("medium", "high", "critical"):
        return {
            "recommended_actions": [],
            "action_proposal_ids": [],
            "status": "response_proposed",
        }

    # No action proposal without valid evidence.
    if (
        not isinstance(evidence_ids, list)
        or not evidence_ids
        or not all(
            isinstance(evidence_id, str) and evidence_id.strip()
            for evidence_id in evidence_ids
        )
    ):
        return {
            "recommended_actions": [],
            "action_proposal_ids": [],
            "requires_human_review": True,
            "escalation_reason": "No valid evidence IDs available",
            "status": "response_review_required",
        }

    # Required incident identifiers must be provided.
    if (
        not isinstance(incident_id, str)
        or not incident_id.strip()
        or not isinstance(correlation_id, str)
        or not correlation_id.strip()
    ):
        return {
            "recommended_actions": [],
            "action_proposal_ids": [],
            "requires_human_review": True,
            "escalation_reason": "Missing incident or correlation ID",
            "status": "response_review_required",
        }

    # Initial conservative action, pending team severity mapping.
    summary = state.get("investigation_summary")

    description = (
        summary.strip()
        if isinstance(summary, str) and summary.strip()
        else f"Security incident {incident_id} requires analyst review."
    )

    proposal_data = {
        "correlation_id": correlation_id,
        "trace_id": trace_id,
        "action_id": f"act-{uuid4().hex}",
        "incident_id": incident_id,
        "action_type": "create_ticket",
        "parameters": {
            "title": f"Review {severity} incident {incident_id}"[:200],
            "description": description[:4000],
            "severity": severity,
        },
        "reason": (
            f"Security incident classified as {severity} "
            "with supporting investigation evidence."
        ),
        "evidence_ids": list(evidence_ids),
        "risk_level": severity,
        "approval_required": True,
        "expires_at": (
            datetime.now(timezone.utc) + timedelta(hours=2)
        ).isoformat(),
    }

    try:
        proposal = ActionProposal.model_validate(proposal_data)
    except ValidationError:
        return {
            "recommended_actions": [],
            "action_proposal_ids": [],
            "requires_human_review": True,
            "escalation_reason": "Action proposal failed contract validation",
            "errors": ["ACTION_PROPOSAL_VALIDATION_FAILED"],
            "status": "response_review_required",
        }

    # Only validated proposals are linked to the incident state.
    action_data = proposal.model_dump(
        mode="json",
        exclude_none=True,
        exclude={"proposal_hash"},
    )

    return {
        "recommended_actions": [action_data],
        "action_proposal_ids": [proposal.action_id],
        "status": "response_proposed",
    }
