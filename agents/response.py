
from agents.state import IncidentState


def response_agent(state: IncidentState) -> dict:
    """Generate simulated security recommendations linked to evidence."""

    severity = state.get("severity", "informational")

    # Evidence collected by the Investigation Agent
    evidence_ids = list(state.get("evidence_ids") or [])

    # -----------------------------------
    # 1. Generate recommendations
    # -----------------------------------

    if severity in ("high", "critical"):
        actions = [
            {
                "action_type": "investigate_source_ip",
                "reason": "High severity security incident",
                "evidence_ids": evidence_ids,
                "approval_required": True,
            }
        ]

    elif severity == "medium":
        actions = [
            {
                "action_type": "review_security_logs",
                "reason": "Medium severity security incident",
                "evidence_ids": evidence_ids,
                "approval_required": True,
            }
        ]

    else:
        actions = []

    # -----------------------------------
    # 2. Return proposed recommendations
    # -----------------------------------

    return {
        "recommended_actions": actions,
        "status": "response_proposed",
    }
