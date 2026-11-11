from typing import TypedDict, Literal


Severity = Literal[
    "informational",
    "low",
    "medium",
    "high",
    "critical"
]


class IncidentState(TypedDict, total=False):

    # Identification de l'incident
    incident_id: str
    investigation_id: str
    correlation_id: str

    # Informations de l'alerte
    alert: dict

    # Résultat du Triage Agent
    severity: Severity
    classification: str

    # Résultat de l'Investigation Agent
    evidence_ids: list[str]
    investigation_summary: str

    # Résultat du Response Agent
    recommended_actions: list[dict]

    # Suivi du workflow
    status: str
    errors: list[str]