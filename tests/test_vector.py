import json
from contextlib import closing

import pytest
from qdrant_client import QdrantClient, models

from rag.contracts import RetrievalRequest
from rag.vector import DIMENSIONS, VectorStore, load_seed


class TestEmbedder:
    """Deterministic routing fixture, not a semantic model or quality benchmark."""
    __test__ = False  # Shared fixture helper, not a pytest test class.
    def __init__(self):
        from rag.model_lock import lock_digest
        self.lock_sha256 = lock_digest()

    def query(self, text):
        vector = [0.0] * DIMENSIONS
        position = 0 if text.lower().startswith("brute force") or text == "password guessing" else 1 if "phishing" in text.lower() else 2
        vector[position] = 1.0
        return vector

    def documents(self, texts):
        return [self.query(text) for text in texts]


def test_qdrant_roundtrip_and_idempotent_ingestion():
    with closing(QdrantClient(":memory:")) as client:
        store = VectorStore(client, TestEmbedder())
        docs = load_seed()
        store.ingest(docs)
        store.ingest(docs)
        assert client.count(store.collection, exact=True).count == len(docs)
        request = RetrievalRequest(correlation_id="corr-1", request_id="ret-1",
                                   incident_id="inc-1", query="password guessing", mode="vector", top_k=1)
        result = store.retrieve(request)
        assert result.result.evidence[0].source_ref == "T1110"
        assert result.result.evidence[0].retrieved_at.utcoffset().total_seconds() == 0
        assert result.request_id == request.request_id
        point_id = result.result.evidence[0].evidence_id
        client.set_payload(store.collection, {"content_sha256": "tampered"}, [point_id])
        with pytest.raises(ValueError, match="hash mismatch"):
            store.retrieve(request)


def test_reject_wrong_collection_dimensions():
    with closing(QdrantClient(":memory:")) as client:
        store = VectorStore(client, TestEmbedder())
        client.create_collection(store.collection, vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE))
        with pytest.raises(ValueError, match="configuration mismatch"):
            store.ingest(load_seed())


def test_seed_rejects_unapproved_source(tmp_path):
    data = [load_seed()[0].model_dump()]
    data[0]["source_url"] = "http://127.0.0.1/secrets"
    path = tmp_path / "seed.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="source URL"):
        load_seed(path)


def test_vector_service_routes_to_adapter(monkeypatch):
    from rag.service import retrieve
    class Unavailable:
        def retrieve(self, request):
            raise TimeoutError("database unavailable")
    monkeypatch.setattr("rag.vector.configured_store", lambda: Unavailable())
    with pytest.raises(TimeoutError):
        retrieve(RetrievalRequest(correlation_id="c", request_id="r", incident_id="i",
                                  query="test", mode="vector"))
