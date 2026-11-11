
from uuid import uuid4

from pydantic import TypeAdapter

from agents.state import IncidentState
from rag.contracts import RetrievalRequest, RetrievalResult
from rag.tool_contracts import ToolResult, ToolError
from rag.tools import rag_tool


RESULT_ADAPTER = TypeAdapter(ToolResult)


def investigation_agent(state: IncidentState) -> dict:
    """Investigate an incident with bounded RAG retries."""

    incident_id = state.get("incident_id") or "unknown"
    correlation_id = state.get("correlation_id") or str(uuid4())
    severity = state.get("severity", "informational")

    alert = state.get("alert") or {}
    title = alert.get("title", "Security incident")
    description = alert.get(
        "description",
        alert.get("summary", "")
    )

    # Build the retrieval request
    request = RetrievalRequest(
        correlation_id=correlation_id,
        request_id=str(uuid4()),
        incident_id=incident_id,
        query=f"{title}. {description}",
        mode="no_rag",
        top_k=5,
    )

    # Maximum 2 attempts: initial call + one retry
    for attempt in range(2):

        response_json = rag_tool(request.model_dump_json())

        result = RESULT_ADAPTER.validate_json(response_json)

        # Stop retrying if retrieval succeeds
        if isinstance(result, RetrievalResult):
            break

        if not isinstance(result, ToolError):
            raise TypeError("Unexpected retrieval result")

        # Retry only temporary errors
        if not result.error.retryable or attempt == 1:
            break

    # Handle retrieval failure
    if isinstance(result, ToolError):
        return {
            "correlation_id": correlation_id,
            "evidence_ids": [],
            "investigation_summary": (
                "Retrieval unavailable; investigation incomplete."
            ),
            "errors": [result.error.code],
            "status": "investigation_failed",
        }

    # Collect evidence IDs
    evidence_ids = [
        evidence.evidence_id
        for evidence in result.result.evidence
    ]

    # Build a basic investigation summary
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
