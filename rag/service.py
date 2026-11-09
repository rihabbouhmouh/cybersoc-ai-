"""Stable retrieval entry point for agent integration."""
from rag.contracts import EvidenceResult, RetrievalRequest, RetrievalResult


def retrieve(request: RetrievalRequest) -> RetrievalResult:
    if request.mode == "vector":
        from rag.vector import configured_store
        return configured_store().retrieve(request)
    if request.mode != "no_rag":
        # Never disguise unavailable retrieval as a successful empty search.
        raise NotImplementedError(f"Retrieval backend not configured: {request.mode}")
    return RetrievalResult(**request.model_dump(), result=EvidenceResult(evidence=[]))
