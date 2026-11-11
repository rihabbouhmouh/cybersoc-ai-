
from agents.state import IncidentState


def response_agent(state: IncidentState) -> dict:
    """Generate simulated security recommendations."""

    severity = state.get("severity", "informational")

    if severity in ("high", "critical"):
        actions = [
            {
                "action_type": "investigate_source_ip",
                "reason": "High severity security incident",
                "approval_required": True,
            }
        ]

    elif severity == "medium":
        actions = [
            {
                "action_type": "review_security_logs",
                "reason": "Medium severity security incident",
                "approval_required": True,
            }
        ]

    else:
        actions = []

    return {
        "recommended_actions": actions,
        "status": "response_proposed",
    }
