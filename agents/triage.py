from agents.state import IncidentState


def triage_agent(state: IncidentState) -> dict:
    """Analyse initiale d'une alerte de sécurité."""

    alert = state.get("alert", {})

    severity = alert.get("severity", "informational")

    allowed_severities = {
        "informational",
        "low",
        "medium",
        "high",
        "critical",
    }

    if severity not in allowed_severities:
        severity = "informational"

    return {
        "severity": severity,
        "status": "triaged",
    }