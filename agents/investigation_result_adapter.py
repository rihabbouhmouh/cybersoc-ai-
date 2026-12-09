
from datetime import datetime

from agents.state import IncidentState
from contracts.models import InvestigationResult


def build_investigation_result(
    state: IncidentState,
    *,
    investigation_id: str,
    model_id: str,
    classification: str | None = None,
    confidence: float | None = None,
    completed_at: datetime | None = None,
) -> InvestigationResult:
    """Convert the final LangGraph state to the shared contract.

    Required metadata must come from the actual investigation.
    No classification, confidence or model identity is invented.
    """

    workflow_status = state.get("status")

    if workflow_status == "investigation_failed":
        contract_status = "failed"

    elif workflow_status in (
        "investigated",
        "response_proposed",
        "response_review_required",
    ):
        contract_status = (
            "needs_review" if confidence is None else "completed"
        )

    else:
        raise ValueError(
            f"Unsupported workflow status: {workflow_status}"
        )

    # Check consistency between proposals and their IDs.
    actions = state.get("recommended_actions") or []
    proposal_ids = state.get("action_proposal_ids") or []

    if not isinstance(actions, list):
        raise ValueError("recommended_actions must be a list")

    if not isinstance(proposal_ids, list):
        raise ValueError("action_proposal_ids must be a list")

    if not all(
        isinstance(action, dict) and "action_id" in action
        for action in actions
    ):
        raise ValueError("Invalid action proposal data")

    expected_ids = [
        action["action_id"]
        for action in actions
    ]

    if proposal_ids != expected_ids:
        raise ValueError(
            "Action proposal IDs do not match proposed actions"
        )

    if contract_status == "failed" and proposal_ids:
        raise ValueError(
            "Failed investigations cannot contain action proposals"
        )

    payload = {
        "correlation_id": state.get("correlation_id"),
        "trace_id": state.get("trace_id"),
        "investigation_id": investigation_id,
        "incident_id": state.get("incident_id"),
        "status": contract_status,
        "severity": state.get("severity"),
        "summary": state.get("investigation_summary"),
        "evidence_ids": list(state.get("evidence_ids") or []),
        "model_id": model_id,
        "action_proposal_ids": list(proposal_ids),
    }

    if contract_status in ("completed", "needs_review"):
        payload.update(
            {
                "classification": classification,
                "confidence": confidence,
                "completed_at": completed_at,
            }
        )

    return InvestigationResult.model_validate(payload)
