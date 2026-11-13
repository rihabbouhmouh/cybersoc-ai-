"""Rank-based fusion of vector and graph evidence; fail explicitly on outages."""
from rag.contracts import EvidenceResult, RetrievalResult

RRF_CONSTANT = 60
CANDIDATE_MULTIPLIER = 3
MIN_CANDIDATES = 10
MAX_CANDIDATES = 50


def candidate_limit(top_k):
    return min(MAX_CANDIDATES, max(MIN_CANDIDATES, top_k * CANDIDATE_MULTIPLIER))


def fuse(vector_evidence, graph_evidence, top_k):
    """Equal-weight RRF using 1-based unique evidence ranks, normalized to [0,1].

    Evidence IDs must identify the same source and text in both indexes. Different
    chunks remain separate. Branch scores are deliberately not averaged.
    """
    evidence, scores = {}, {}
    for branch in (vector_evidence, graph_evidence):
        seen = set()
        rank = 0
        for item in branch:
            key = item.evidence_id
            if key in evidence:
                previous = evidence[key]
                if (previous.source_type, previous.source_ref, previous.text_excerpt, previous.provenance) != (
                    item.source_type, item.source_ref, item.text_excerpt, item.provenance
                ):
                    raise ValueError("Conflicting content or provenance for the same evidence ID")
            else:
                evidence[key] = item
            if key in seen:
                continue
            seen.add(key)
            rank += 1
            scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_CONSTANT + rank)
    ordered = sorted(scores, key=lambda key: (-scores[key], key))[:top_k]
    theoretical_max = 2.0 / (RRF_CONSTANT + 1)
    return [evidence[key].model_copy(update={"score": min(1.0, scores[key] / theoretical_max)})
            for key in ordered]


def retrieve_hybrid(request, vector_retrieve=None, graph_retrieve=None):
    # Lazy loading keeps No-RAG and graph-only use independent of model loading.
    if vector_retrieve is None:
        from rag.vector import configured_store
        vector_retrieve = configured_store().retrieve
    if graph_retrieve is None:
        from knowledge_graph.store import configured_graph
        graph_retrieve = configured_graph().retrieve
    branches = []
    for mode, retriever in (("vector", vector_retrieve), ("graph", graph_retrieve)):
        child = request.model_copy(update={"mode": mode, "top_k": candidate_limit(request.top_k)})
        result = retriever(child)
        # Never fuse an accidentally cached result from a different incident/query.
        actual = result.model_dump(exclude={"result"})
        if actual != child.model_dump():
            raise ValueError("Hybrid branch returned a mismatched request identity")
        if any(not request.filters.matches(e.source_type, e.source_ref) or
               (request.include_provenance and e.provenance is None) for e in result.result.evidence):
            raise ValueError("Hybrid branch violated filters or omitted requested provenance")
        branches.append(result.result.evidence)
    return RetrievalResult(**request.model_dump(), result=EvidenceResult(
        evidence=fuse(branches[0], branches[1], request.top_k)))
