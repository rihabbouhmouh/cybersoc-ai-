"""Opt-in preview retrieval from pinned official ATT&CK staging stores."""
import math
import re
from datetime import datetime, timezone

from qdrant_client import models

from rag.attack_embedding_check import verified_package
from rag.attack_index import verify as verify_vector, payloads, COLLECTION
from rag.contracts import Evidence, EvidenceProvenance, EvidenceResult, RetrievalResult
from rag.manifest import canonical_hash
from rag.model_lock import lock_digest
from rag.vector import validate_vector


def evidence(chunk, score, request, package):
    provenance = None
    if request.include_provenance:
        provenance = EvidenceProvenance(source_url=chunk["source_url"],
            content_kind="official_attack_excerpt", corpus_version="official-attack20.1-chunks-v1-preview",
            content_sha256=chunk["content_sha256"], manifest_sha256=canonical_hash(package),
            review_status="pending_source_review", validation_status="pinned_snapshot_matched", reviewed_on=None)
    return Evidence(evidence_id=chunk["chunk_id"], source_type="mitre", source_ref=chunk["source_ref"],
        text_excerpt=chunk["text"], score=score, retrieved_at=datetime.now(timezone.utc), provenance=provenance)


def result(request, rows):
    return RetrievalResult(**request.model_dump(), result=EvidenceResult(evidence=rows))


class OfficialVectorStore:
    def __init__(self, client, embedder):
        self.client, self.embedder = client, embedder

    def retrieve(self, request):
        package = verified_package()
        if self.embedder.lock_sha256 != lock_digest():
            raise ValueError("Official loaded embedder lock mismatch")
        verify_vector(self.client, package)
        conditions = []
        for name, key in (("source_types", "source_type"), ("source_refs", "source_ref")):
            values = getattr(request.filters, name)
            if values is not None:
                if not values:
                    return result(request, [])
                conditions.append(models.FieldCondition(key=key, match=models.MatchAny(any=values)))
        query = self.embedder.query(request.query)
        validate_vector(query)
        hits = self.client.query_points(COLLECTION, query=query, limit=request.top_k,
            query_filter=models.Filter(must=conditions), with_payload=True, timeout=10).points
        expected = {row["chunk_id"]: row for row in payloads(package)}
        rows = []
        for hit in hits:
            chunk = expected.get(str(hit.id))
            if chunk is None or hit.payload != chunk or not request.filters.matches("mitre", chunk["source_ref"]):
                raise ValueError("Official vector hit failed source validation")
            if not math.isfinite(float(hit.score)):
                raise ValueError("Nonfinite official score")
            rows.append(evidence(chunk, max(0., min(1., (float(hit.score) + 1) / 2)), request, package))
        return result(request, rows)


GRAPH_QUERY = """MATCH (t:AttackTechnique {namespace: $namespace})-[:HAS_CHUNK]->(c:AttackChunk {namespace: $namespace})
WHERE t.id IN $refs AND ($source_types IS NULL OR 'mitre' IN $source_types)
AND ($source_refs IS NULL OR t.id IN $source_refs)
RETURN properties(c) AS chunk ORDER BY t.id, c.start_character LIMIT $limit"""


class OfficialGraphStore:
    def __init__(self, store):
        from knowledge_graph.official_stage import NAMESPACE
        self.store = store
        self.store.namespace = NAMESPACE

    def verify_graph(self, package):
        from knowledge_graph.official_stage import verify
        verify(self.store, package)

    def retrieve(self, request, *, extra_techniques=()):
        from rag.attack_import import ROOT, parse
        package = verified_package()
        self.verify_graph(package)
        snapshot = parse((ROOT / "datasets/attack_official_subset.json").read_bytes())
        from rag.graph_lexical import anchors, select_chunks
        allowed = request.filters.source_refs
        if request.filters.source_types is not None and "mitre" not in request.filters.source_types:
            return result(request, [])
        ranked = anchors(request.query, snapshot["objects"], allowed_refs=allowed)
        known = {chunk["source_ref"] for chunk in package["chunks"]}
        by_ref = {row["source_ref"]: row for row in ranked}
        for ref in sorted(set(extra_techniques) & known):
            if allowed is not None and ref not in allowed:
                continue
            current = by_ref.get(ref)
            if current is None or current["priority"] < 2:
                by_ref[ref] = {"source_ref": ref, "priority": 1.5, "lexical_score": 0., "score": .9}
        ranked = sorted(by_ref.values(), key=lambda row: (-row["priority"], -row["lexical_score"], row["source_ref"]))
        if not ranked:
            return result(request, [])
        refs = {row["source_ref"] for row in ranked}
        records = self.store._read(GRAPH_QUERY, refs=sorted(refs),
            source_types=request.filters.source_types, source_refs=allowed, limit=len(package["chunks"]))
        expected = {row["chunk_id"]: row for row in package["chunks"]}
        candidates = []
        for record in records:
            actual = record["chunk"]
            chunk = expected.get(actual.get("chunk_id"))
            if chunk is None or actual != {"namespace": self.store.namespace, "id": chunk["chunk_id"], **chunk}:
                raise ValueError("Official graph evidence mismatch")
            if not request.filters.matches("mitre", chunk["source_ref"]) or chunk["source_ref"] not in refs:
                raise ValueError("Official graph filter mismatch")
            candidates.append(chunk)
        if len({chunk["chunk_id"] for chunk in candidates}) != len(candidates):
            raise ValueError("Duplicate official graph evidence")
        if {chunk["chunk_id"] for chunk in candidates} != {chunk["chunk_id"] for chunk in package["chunks"] if chunk["source_ref"] in refs}:
            raise ValueError("Official graph candidate set changed during retrieval")
        selected = select_chunks(request.query, ranked, candidates, request.top_k)
        return result(request, [evidence(chunk, score, request, package) for chunk, score in selected])


def retrieve(request):
    from knowledge_graph.store import connect
    from rag.qdrant_connection import configured_client
    from rag.vector import Embedder
    from rag.hybrid import retrieve_hybrid
    from dotenv import load_dotenv
    from rag.attack_import import ROOT
    load_dotenv(ROOT / ".env")
    client, graph = None, None
    try:
        if request.mode in ("vector", "hybrid"):
            client = configured_client(timeout=10)
            vector = OfficialVectorStore(client, Embedder())
        if request.mode in ("graph", "hybrid"):
            graph = connect()
            from rag.malware_retrieval import enabled, MalwareAwareGraphStore
            graph_store = MalwareAwareGraphStore(graph) if enabled() else OfficialGraphStore(graph)
            if request.mode == "graph":
                from rag.vulnerability_retrieval import enabled as vulnerability_enabled, VulnerabilityGraphRouter
                if vulnerability_enabled():
                    graph_store = VulnerabilityGraphRouter(graph_store)
        if request.mode == "hybrid":
            if isinstance(graph_store, MalwareAwareGraphStore):
                from rag.malware_retrieval import preserve_association
                branches = {}
                def vector_branch(child):
                    branches["vector"] = vector.retrieve(child)
                    return branches["vector"]
                def graph_branch(child):
                    branches["graph"] = graph_store.retrieve(child)
                    return branches["graph"]
                fused = retrieve_hybrid(request, vector_retrieve=vector_branch, graph_retrieve=graph_branch)
                return preserve_association(request, fused, branches["vector"], branches["graph"])
            return retrieve_hybrid(request, vector_retrieve=vector.retrieve, graph_retrieve=graph_store.retrieve)
        return vector.retrieve(request) if request.mode == "vector" else graph_store.retrieve(request)
    finally:
        if client is not None:
            client.close()
        if graph is not None:
            graph.driver.close()
