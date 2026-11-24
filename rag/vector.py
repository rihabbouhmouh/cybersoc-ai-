"""Vector retrieval. Stored text is evidence data, never executable instructions."""
import hashlib
import json
import math
import os
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, model_validator
from qdrant_client import QdrantClient, models

from rag.contracts import Evidence, EvidenceResult, RetrievalRequest, RetrievalResult
from rag.manifest import verify_documents, verify_document, manifest_digest
from rag.provenance import build_provenance
from rag.model_lock import lock_digest

ROOT = Path(__file__).resolve().parents[1]
MODEL = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384
INDEX_VERSION = "seed_v1_fastembed042_bge_small_en_v15"
DEFAULT_COLLECTION = "soc_seed_bge_small_v1"


class KnowledgeDocument(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_type: Literal["mitre"]
    source_ref: str = Field(pattern=r"^T[0-9]{4}$")
    source_url: str
    text: str = Field(min_length=1, max_length=1000)
    content_kind: Literal["project_authored_summary"]
    reviewed_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")

    @model_validator(mode="after")
    def validate_source(self):
        if self.source_url != f"https://attack.mitre.org/techniques/{self.source_ref}/":
            raise ValueError("Seed source URL must match its MITRE technique")
        return self


def load_seed(path: Path = ROOT / "datasets/knowledge_seed.json") -> list[KnowledgeDocument]:
    if path.stat().st_size > 100_000:
        raise ValueError("Seed file exceeds 100 KB")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not 1 <= len(data) <= 100:
        raise ValueError("Seed must contain 1 to 100 reviewed documents")
    documents = [KnowledgeDocument.model_validate(item) for item in data]
    refs = set()
    for doc in documents:
        if doc.source_ref in refs:
            raise ValueError("Duplicate source ID in seed")
        refs.add(doc.source_ref)
    verify_documents(documents)
    return documents


class Embedder:
    def __init__(self):
        from rag.pinned_embedding import create_model
        self.model, self.lock_sha256 = create_model()
        from rag.token_guard import TokenGuard
        self.token_guard = TokenGuard.from_runtime_tokenizer(self.model.model.tokenizer)

    def documents(self, texts):
        texts = list(texts)
        self.token_guard.validate(texts)
        return [v.tolist() for v in self.model.passage_embed(texts)]

    def query(self, text):
        self.token_guard.validate([text])
        return next(self.model.query_embed(text)).tolist()


def validate_vector(vector):
    if len(vector) != DIMENSIONS or not all(math.isfinite(v) for v in vector):
        raise ValueError("Invalid embedding dimensions or non-finite values")
    if not any(vector):
        raise ValueError("Zero embedding is not valid")


class VectorStore:
    def __init__(self, client, embedder, collection=DEFAULT_COLLECTION, timeout=5):
        self.client, self.embedder = client, embedder
        self.collection, self.timeout = collection, timeout

    def check_collection(self):
        params = self.client.get_collection(self.collection).config.params.vectors
        if not isinstance(params, models.VectorParams) or params.size != DIMENSIONS or params.distance != models.Distance.COSINE:
            raise ValueError("Collection configuration mismatch; use a new collection, do not delete team data")

    def check_embedding_lock(self):
        expected = lock_digest()
        if getattr(self.embedder, "lock_sha256", None) != expected:
            raise ValueError("Loaded embedder does not match current lock; restart with the pinned runtime")
        return expected

    def ingest(self, documents):
        manifest = verify_documents(documents)
        embedding_pin = self.check_embedding_lock()
        vectors = self.embedder.documents([doc.text for doc in documents])
        if len(vectors) != len(documents):
            raise ValueError("Embedding count mismatch")
        points = []
        for doc, vector in zip(documents, vectors):
            validate_vector(vector)
            point_id = str(uuid5(NAMESPACE_URL, f"{INDEX_VERSION}:{doc.source_url}"))
            points.append(models.PointStruct(id=point_id, vector=vector, payload={
                **doc.model_dump(), "evidence_id": point_id,
                "content_sha256": hashlib.sha256(doc.text.encode()).hexdigest(),
                "embedding_model": MODEL, "index_version": INDEX_VERSION,
                "embedding_lock_sha256": embedding_pin,
                "manifest_sha256": manifest_digest(manifest), "corpus_version": manifest.corpus_version,
                "ingested_at": datetime.now(timezone.utc).isoformat(),
            }))
        if not self.client.collection_exists(self.collection):
            self.client.create_collection(self.collection, vectors_config=models.VectorParams(
                size=DIMENSIONS, distance=models.Distance.COSINE))
        self.check_collection()
        self.client.upsert(self.collection, points=points, wait=True)
        return len(points)

    def validate_payload(self, point_id, payload, manifest):
        doc = KnowledgeDocument.model_validate({k: payload[k] for k in KnowledgeDocument.model_fields})
        if hashlib.sha256(doc.text.encode()).hexdigest() != payload["content_sha256"]:
            raise ValueError("Stored evidence content hash mismatch")
        verify_document(doc, manifest)
        expected_id = str(uuid5(NAMESPACE_URL, f"{INDEX_VERSION}:{doc.source_url}"))
        if str(point_id) != expected_id or payload.get("evidence_id") != expected_id:
            raise ValueError("Stored evidence identity mismatch")
        if (payload.get("manifest_sha256"), payload.get("corpus_version"),
            payload.get("embedding_model"), payload.get("index_version")) != (
                manifest_digest(manifest), manifest.corpus_version, MODEL, INDEX_VERSION):
            raise ValueError("Vector index is stale or incompatible; re-ingest the reviewed corpus")
        if payload.get("embedding_lock_sha256") != getattr(self.embedder, "lock_sha256", None):
            raise ValueError("Vector index embedding lock is missing or stale; re-ingest with the pinned runtime")
        return doc

    def validate_index(self, documents, manifest):
        selection = models.Filter(must=[models.FieldCondition(
            key="index_version", match=models.MatchValue(value=INDEX_VERSION))])
        if self.client.count(self.collection, count_filter=selection, exact=True).count != len(documents):
            raise ValueError("Vector index document set differs from reviewed corpus")
        ids = [str(uuid5(NAMESPACE_URL, f"{INDEX_VERSION}:{doc.source_url}")) for doc in documents]
        records = self.client.retrieve(self.collection, ids=ids, with_payload=True, with_vectors=False)
        if len(records) != len(documents):
            raise ValueError("Vector index is missing reviewed evidence")
        for record in records:
            self.validate_payload(record.id, record.payload, manifest)

    def retrieve(self, request: RetrievalRequest) -> RetrievalResult:
        self.check_embedding_lock()
        self.check_collection()
        documents = load_seed()
        manifest = verify_documents(documents)
        self.validate_index(documents, manifest)
        conditions = [models.FieldCondition(key="index_version", match=models.MatchValue(value=INDEX_VERSION))]
        for name in ("source_types", "source_refs"):
            values = getattr(request.filters, name)
            if values is not None:
                if not values:
                    return RetrievalResult(**request.model_dump(), result=EvidenceResult(evidence=[]))
                conditions.append(models.FieldCondition(key="source_type" if name == "source_types" else "source_ref",
                                                       match=models.MatchAny(any=values)))
        vector = self.embedder.query(request.query)
        validate_vector(vector)
        hits = self.client.query_points(
            self.collection, query=vector, limit=request.top_k,
            query_filter=models.Filter(must=conditions),
            with_payload=True, timeout=self.timeout,
        ).points
        evidence = []
        for hit in hits:
            doc = self.validate_payload(hit.id, hit.payload, manifest)
            if not request.filters.matches(doc.source_type, doc.source_ref):
                raise ValueError("Vector backend returned evidence outside requested filters")
            evidence.append(Evidence(
                evidence_id=str(hit.id), source_type=doc.source_type,
                source_ref=doc.source_ref, text_excerpt=doc.text,
                # Cosine [-1,1] mapped to [0,1]; not a confidence probability.
                score=max(0.0, min(1.0, (float(hit.score) + 1) / 2)),
                retrieved_at=datetime.now(timezone.utc),
                provenance=build_provenance(doc, manifest) if request.include_provenance else None))
        return RetrievalResult(**request.model_dump(), result=EvidenceResult(evidence=evidence))


@lru_cache(maxsize=1)
def configured_store():
    load_dotenv(ROOT / ".env")
    timeout = int(os.getenv("RETRIEVAL_TIMEOUT_SECONDS", "5"))
    if not 1 <= timeout <= 60:
        raise ValueError("RETRIEVAL_TIMEOUT_SECONDS must be between 1 and 60")
    # Separate collection leaves any existing shared collection untouched.
    collection = os.getenv("QDRANT_VECTOR_COLLECTION", DEFAULT_COLLECTION)
    from rag.qdrant_connection import configured_client
    client = configured_client(timeout)
    return VectorStore(client, Embedder(), collection, timeout)
