
from agents.state import IncidentState
from contracts.models import AlertEvent, InvestigationRequest


SEVERITY_PRIORITY = {
    "informational": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


def prepare_runner_state(
    request: InvestigationRequest,
    alerts: list[AlertEvent],
) -> IncidentState:
    """Prepare LangGraph state from backend contracts."""

    if not alerts:
        raise ValueError("No alerts provided for investigation")

    # Ensure that all required alerts are available.
    alerts_by_id = {
        alert.event_id: alert
        for alert in alerts
    }

    if len(alerts_by_id) != len(alerts):
        raise ValueError("Duplicate alert IDs")

    missing_ids = [
        alert_id
        for alert_id in request.alert_ids
        if alert_id not in alerts_by_id
    ]

    if missing_ids:
        raise ValueError(
            "Investigation request references missing alerts"
        )

    # Select the highest-severity referenced alert.
    selected_alert = max(
        (
            alerts_by_id[alert_id]
            for alert_id in request.alert_ids
        ),
        key=lambda event: SEVERITY_PRIORITY[
            event.alert.severity.value
        ],
    )

    payload = selected_alert.alert

    state: IncidentState = {
        # Backend identifiers
        "incident_id": request.incident_id,
        "investigation_id": request.investigation_id,
        "correlation_id": request.correlation_id,
        "trace_id": request.trace_id,

        # Retrieval configuration
        "investigation_mode": request.mode.value,

        # Alert selected for initial investigation
        "alert": {
            "title": payload.title,
            "severity": payload.severity.value,
            "description": payload.summary or "",
            "source_ip": (
                str(payload.source_ip)
                if payload.source_ip is not None
                else None
            ),
            "target_host_id": payload.target_host_id,
            "rule_id": payload.rule_id,
            "alert_ids": list(request.alert_ids),
        },
    }

    return state
