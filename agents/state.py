
from typing import TypedDict, Literal


Severity = Literal[
    "informational",
    "low",
    "medium",
    "high",
    "critical",
]


InvestigationMode = Literal[
    "no_rag",
    "vector_rag",
    "graph_rag",
    "hybrid_rag",
]


class IncidentState(TypedDict, total=False):

    # Incident identification
    incident_id: str
    investigation_id: str
    correlation_id: str
    trace_id: str | None

    # Alert information
    alert: dict

    # Triage Agent results
    severity: Severity
    classification: str
    next_check: str

    # Investigation configuration
    investigation_mode: InvestigationMode

    # Investigation Agent results
    evidence_ids: list[str]
    retrieved_evidence: list[dict]
    investigation_summary: str

    # Threat Intelligence enrichment
    cve_id: str
    threat_intelligence: dict
    threat_intelligence_status: str

    # Response Agent results
    recommended_actions: list[dict]
    action_proposal_ids: list[str]

    # Human escalation
    requires_human_review: bool
    escalation_reason: str
    retry_count: int

    # Workflow tracking
    status: str
    errors: list[str]
