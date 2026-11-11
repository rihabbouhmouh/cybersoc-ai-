
from uuid import uuid4

from pydantic import TypeAdapter

from agents.state import IncidentState
from rag.contracts import RetrievalRequest, RetrievalResult
from rag.tool_contracts import ToolResult, ToolError
from rag.tools import rag_tool


RESULT_ADAPTER = TypeAdapter(ToolResult)

MAX_ATTEMPTS = 2


def investigation_agent(state: IncidentState) -> dict:
    """Investigate an incident with retry and human escalation."""

    incident_id = state.get("incident_id") or "unknown"
    correlation_id = state.get("correlation_id") or str(uuid4())
    severity = state.get("severity", "informational")

    alert = state.get("alert") or {}
    title = alert.get("title", "Security incident")
    description = alert.get(
        "description",
        alert.get("summary", "")
    )

    request = RetrievalRequest(
        correlation_id=correlation_id,
        request_id=str(uuid4()),
        incident_id=incident_id,
        query=f"{title}. {description}",
        mode="no_rag",
        top_k=5,
    )

    # Maximum 2 attempts: initial call + one retry
    attempts = 0

    for attempt in range(MAX_ATTEMPTS):
        attempts += 1

        response_json = rag_tool(request.model_dump_json())
        result = RESULT_ADAPTER.validate_json(response_json)

        if isinstance(result, RetrievalResult):
            break

        if not isinstance(result, ToolError):
            raise TypeError("Unexpected retrieval result")

        if not result.error.retryable:
            break

    retry_count = attempts - 1

    # Human escalation if retrieval failed
    if isinstance(result, ToolError):
        return {
            "correlation_id": correlation_id,
            "evidence_ids": [],
            "investigation_summary": (
                "Retrieval failed. Human analyst review required."
            ),
            "requires_human_review": True,
            "escalation_reason": (
                f"RAG retrieval failure: {result.error.code}"
            ),
            "retry_count": retry_count,
            "errors": [result.error.code],
            "status": "investigation_failed",
        }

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
        "requires_human_review": False,
        "retry_count": retry_count,
        "status": "investigated",
    }
