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
RETURN properties(c) AS chunk ORDER BY CASE WHEN t.id IN $explicit_refs THEN 0 ELSE 1 END, t.id, c.start_character LIMIT $limit"""


class OfficialGraphStore:
    def __init__(self, store):
        from knowledge_graph.official_stage import NAMESPACE
        self.store = store
        self.store.namespace = NAMESPACE

    def retrieve(self, request):
        from knowledge_graph.official_stage import verify
        from rag.attack_import import ROOT, parse
        package = verified_package()
        verify(self.store, package)
        snapshot = parse((ROOT / "datasets/attack_official_subset.json").read_bytes())
        explicit = set(re.findall(r"\bT[0-9]{4}\b", request.query.upper()))
        named = set()
        for obj in snapshot["objects"]:
            if re.search(r"(?<!\w)" + re.escape(obj["name"]) + r"(?!\w)", request.query, re.IGNORECASE):
                named.update(r["external_id"] for r in obj["external_references"] if r.get("source_name") == "mitre-attack")
        if not explicit and not named:
            return result(request, [])
        records = self.store._read(GRAPH_QUERY, refs=sorted(explicit | named),
            explicit_refs=sorted(explicit),
            source_types=request.filters.source_types, source_refs=request.filters.source_refs, limit=request.top_k)
        expected = {row["chunk_id"]: row for row in package["chunks"]}
        rows = []
        for record in records:
            actual = record["chunk"]
            chunk = expected.get(actual.get("chunk_id"))
            if chunk is None or actual != {"namespace": self.store.namespace, "id": chunk["chunk_id"], **chunk}:
                raise ValueError("Official graph evidence mismatch")
            if not request.filters.matches("mitre", chunk["source_ref"]) or chunk["source_ref"] not in explicit | named:
                raise ValueError("Official graph filter mismatch")
            rows.append(evidence(chunk, 1.0 if chunk["source_ref"] in explicit else .8, request, package))
        return result(request, rows)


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
            graph_store = OfficialGraphStore(graph)
        if request.mode == "hybrid":
            return retrieve_hybrid(request, vector_retrieve=vector.retrieve, graph_retrieve=graph_store.retrieve)
        return vector.retrieve(request) if request.mode == "vector" else graph_store.retrieve(request)
    finally:
        if client is not None:
            client.close()
        if graph is not None:
            graph.driver.close()
