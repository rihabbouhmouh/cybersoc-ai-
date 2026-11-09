"""Minimal integration seam; database-backed retrieval is not implemented yet."""
from rag.contracts import EvidenceResult, RetrievalRequest, RetrievalResult


def retrieve(request: RetrievalRequest) -> RetrievalResult:
    if request.mode != "no_rag":
        # Never disguise unavailable retrieval as a successful empty search.
        raise NotImplementedError(f"Retrieval backend not configured: {request.mode}")
    return RetrievalResult(**request.model_dump(), result=EvidenceResult(evidence=[]))
