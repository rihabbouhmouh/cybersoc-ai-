
from uuid import uuid4

from pydantic import TypeAdapter, ValidationError

from agents.state import IncidentState

from rag.contracts import (
    RetrievalRequest,
    RetrievalResult,
)
from rag.tool_contracts import ToolResult, ToolError
from rag.tools import rag_tool, knowledge_graph_tool

from threat_intel.contracts import (
    EnrichmentRequest,
    EnrichmentResult,
    EnrichmentError,
    EnrichmentToolResult,
)
from threat_intel.tools import threat_intelligence_tool


RAG_ADAPTER = TypeAdapter(ToolResult)
TI_ADAPTER = TypeAdapter(EnrichmentToolResult)

MAX_ATTEMPTS = 2

INVESTIGATION_MODE_MAPPING = {
    "no_rag": "no_rag",
    "vector_rag": "vector",
    "graph_rag": "graph",
    "hybrid_rag": "hybrid",
}


def investigation_agent(state: IncidentState) -> dict:
    """Investigate an incident with traceable, validated evidence."""

    incident_id = state.get("incident_id") or "unknown"
    correlation_id = state.get("correlation_id") or str(uuid4())
    trace_id = state.get("trace_id")
    severity = state.get("severity", "informational")

    alert = state.get("alert") or {}

    title = alert.get("title", "Security incident")
    description = alert.get(
        "description",
        alert.get("summary", "")
    )

    # -----------------------------------
    # 1. Investigation mode selection
    # -----------------------------------

    investigation_mode = state.get(
        "investigation_mode", "no_rag"
    )

    rag_mode = INVESTIGATION_MODE_MAPPING.get(
        investigation_mode
    )

    if rag_mode is None:
        return {
            "correlation_id": correlation_id,
            "evidence_ids": [],
            "retrieved_evidence": [],
            "investigation_summary": (
                "Invalid investigation mode. "
                "Human analyst review required."
            ),
            "requires_human_review": True,
            "escalation_reason": (
                f"Unsupported investigation mode: "
                f"{investigation_mode}"
            ),
            "retry_count": 0,
            "errors": ["INVALID_INVESTIGATION_MODE"],
            "status": "investigation_failed",
        }

    # -----------------------------------
    # 2. Select retrieval tool
    # -----------------------------------

    if rag_mode == "graph":
        retrieval_tool = knowledge_graph_tool
    else:
        retrieval_tool = rag_tool

    # -----------------------------------
    # 3. RAG / Knowledge Graph retrieval
    # -----------------------------------

    request = RetrievalRequest(
        correlation_id=correlation_id,
        trace_id=trace_id,
        request_id=str(uuid4()),
        incident_id=incident_id,
        query=f"{title}. {description}",
        mode=rag_mode,
        top_k=5,
        include_provenance=True,
    )

    attempts = 0

    for attempt in range(MAX_ATTEMPTS):
        attempts += 1

        try:
            response_json = retrieval_tool(
                request.model_dump_json()
            )

            result = RAG_ADAPTER.validate_json(
                response_json
            )

        except (ValidationError, ValueError, TypeError):
            return {
                "correlation_id": correlation_id,
                "evidence_ids": [],
                "retrieved_evidence": [],
                "recommended_actions": [],
                "action_proposal_ids": [],
                "investigation_summary": (
                    "Retrieval returned an invalid response. "
                    "Human analyst review required."
                ),
                "requires_human_review": True,
                "escalation_reason": (
                    "Retrieval response validation failed"
                ),
                "retry_count": attempts - 1,
                "errors": ["RETRIEVAL_VALIDATION_FAILED"],
                "status": "investigation_failed",
            }

        if isinstance(result, RetrievalResult):
            break

        if not isinstance(result, ToolError):
            raise TypeError("Unexpected retrieval result")

        if not result.error.retryable:
            break

    retry_count = attempts - 1

    if isinstance(result, ToolError):
        return {
            "correlation_id": correlation_id,
            "evidence_ids": [],
            "retrieved_evidence": [],
            "investigation_summary": (
                "RAG retrieval failed. "
                "Human analyst review required."
            ),
            "requires_human_review": True,
            "escalation_reason": (
                f"RAG retrieval failure: "
                f"{result.error.code}"
            ),
            "retry_count": retry_count,
            "errors": [result.error.code],
            "status": "investigation_failed",
        }

    # -----------------------------------
    # 4. Preserve validated evidence
    # -----------------------------------

    # Provenance is retained when supplied by the RAG tool.
    # Never generate or fabricate missing provenance metadata.

    retrieved_evidence = [
        evidence.model_dump(mode="json")
        for evidence in result.result.evidence
    ]

    evidence_ids = [
        evidence["evidence_id"]
        for evidence in retrieved_evidence
    ]

    # -----------------------------------
    # 5. Optional Threat Intelligence
    # -----------------------------------

    cve_id = state.get("cve_id") or alert.get(
        "cve_id"
    )

    ti_status = "not_applicable"
    ti_data = {}

    if cve_id:
        try:
            ti_request = EnrichmentRequest(
                correlation_id=correlation_id,
                trace_id=trace_id,
                request_id=str(uuid4()),
                incident_id=incident_id,
                cve_id=cve_id,
                mode="offline",
            )

        except ValidationError:
            return {
                "correlation_id": correlation_id,
                "evidence_ids": evidence_ids,
                "retrieved_evidence": retrieved_evidence,
                "investigation_summary": (
                    "Invalid CVE identifier. "
                    "Human review required."
                ),
                "cve_id": str(cve_id),
                "threat_intelligence_status": "failed",
                "requires_human_review": True,
                "escalation_reason": "Invalid CVE identifier",
                "retry_count": retry_count,
                "errors": ["INVALID_CVE_ID"],
                "status": "investigation_failed",
            }

        ti_attempts = 0

        for ti_attempt in range(MAX_ATTEMPTS):
            ti_attempts += 1

            ti_response = threat_intelligence_tool(
                ti_request.model_dump_json()
            )

            ti_result = TI_ADAPTER.validate_json(
                ti_response
            )

            if isinstance(ti_result, EnrichmentResult):
                break

            if not isinstance(ti_result, EnrichmentError):
                raise TypeError(
                    "Unexpected Threat Intelligence result"
                )

            if not ti_result.error.retryable:
                break

        retry_count += ti_attempts - 1

        if isinstance(ti_result, EnrichmentError):
            return {
                "correlation_id": correlation_id,
                "cve_id": cve_id,
                "evidence_ids": evidence_ids,
                "retrieved_evidence": retrieved_evidence,
                "threat_intelligence_status": "failed",
                "investigation_summary": (
                    "Threat Intelligence enrichment failed. "
                    "Human analyst review required."
                ),
                "requires_human_review": True,
                "escalation_reason": (
                    "Threat Intelligence failure: "
                    f"{ti_result.error.code}"
                ),
                "retry_count": retry_count,
                "errors": [ti_result.error.code],
                "status": "investigation_failed",
            }

        ti_data = ti_result.result.record.model_dump(
            mode="json"
        )
        ti_status = "success"

    # -----------------------------------
    # 6. Investigation result
    # -----------------------------------

    summary = (
        f"Investigation for {incident_id}. "
        f"Severity: {severity}. "
        f"Retrieved evidence: {len(evidence_ids)}."
    )

    if ti_status == "success":
        summary += f" CVE enrichment: {cve_id}."

    return {
        "correlation_id": correlation_id,
        "evidence_ids": evidence_ids,
        "retrieved_evidence": retrieved_evidence,
        "investigation_summary": summary,
        "threat_intelligence": ti_data,
        "threat_intelligence_status": ti_status,
        "requires_human_review": False,
        "retry_count": retry_count,
        "status": "investigated",
    }
