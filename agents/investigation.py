
from uuid import uuid4

from agents.state import IncidentState
from rag.contracts import RetrievalRequest
from rag.service import retrieve


def investigation_agent(state: IncidentState) -> dict:
    """Investigate an incident using the retrieval service."""

    incident_id = state.get("incident_id", "unknown")
    correlation_id = state.get("correlation_id") or str(uuid4())
    severity = state.get("severity", "informational")

    alert = state.get("alert") or {}
    title = alert.get("title", "Security incident")
    description = alert.get("description", alert.get("summary", ""))

    # Build a validated retrieval request
    request = RetrievalRequest(
        correlation_id=correlation_id,
        request_id=str(uuid4()),
        incident_id=incident_id,
        query=f"{title}. {description}",
        mode="no_rag",
        top_k=5,
    )

    # Call Student 3's retrieval service
    result = retrieve(request)

    # Collect evidence identifiers
    evidence_ids = [
        evidence.evidence_id
        for evidence in result.result.evidence
    ]

    summary = (
        f"Investigation for {incident_id}. "
        f"Severity: {severity}. "
        f"Retrieved evidence: {len(evidence_ids)}."
    )

    return {
        "correlation_id": correlation_id,
        "investigation_summary": summary,
        "evidence_ids": evidence_ids,
        "status": "investigated",
    }
