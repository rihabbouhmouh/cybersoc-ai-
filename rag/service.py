"""Stable retrieval entry point for agent integration."""
from rag.contracts import EvidenceResult, RetrievalRequest, RetrievalResult


def retrieve(request: RetrievalRequest) -> RetrievalResult:
    # Server-side preview configuration, never a model-controlled request field.
    if request.mode != "no_rag":
        from rag.corpus_config import selected_corpus
        corpus = selected_corpus()
        if corpus == "official_attack20_1_preview":
            from rag.official_retrieval import retrieve as official_retrieve
            return official_retrieve(request)
    if request.mode == "hybrid":
        from rag.hybrid import retrieve_hybrid
        return retrieve_hybrid(request)
    if request.mode == "graph":
        from knowledge_graph.store import configured_graph
        return configured_graph().retrieve(request)
    if request.mode == "vector":
        from rag.vector import configured_store
        return configured_store().retrieve(request)
    if request.mode != "no_rag":
        # Never disguise unavailable retrieval as a successful empty search.
        raise NotImplementedError(f"Retrieval backend not configured: {request.mode}")
    return RetrievalResult(**request.model_dump(), result=EvidenceResult(evidence=[]))
