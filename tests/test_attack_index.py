import pytest
from qdrant_client import QdrantClient, models

from rag.attack_embedding_check import verified_package
from rag.attack_index import ingest, verify, COLLECTION
from rag.model_lock import lock_digest


class FakeEmbedder:
    lock_sha256 = lock_digest()

    def documents(self, texts):
        return [[1.0] + [0.0] * 383 for _ in texts]


def test_isolated_index_ingestion_is_idempotent_and_preserves_other_collection():
    client = QdrantClient(":memory:")
    client.create_collection("team_collection", vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE))
    package = verified_package()
    assert ingest(client, package, FakeEmbedder())["points"] == 23
    assert ingest(client, package, FakeEmbedder())["verified"] is True
    assert verify(client, package)["runtime_selected"] is False
    assert client.collection_exists("team_collection")
    client.close()


def test_tampered_staging_record_rejected_without_repair():
    client = QdrantClient(":memory:")
    package = verified_package()
    ingest(client, package, FakeEmbedder())
    point_id = package["chunks"][0]["chunk_id"]
    client.set_payload(COLLECTION, payload={"text": "tampered"}, points=[point_id])
    with pytest.raises(ValueError):
        ingest(client, package, FakeEmbedder())
    assert client.retrieve(COLLECTION, ids=[point_id])[0].payload["text"] == "tampered"
    client.close()
