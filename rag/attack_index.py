"""Operator-only official ATT&CK staging index; not selected by runtime retrieval."""
import argparse
import os

from dotenv import load_dotenv
from qdrant_client import QdrantClient, models

from rag.attack_embedding_check import verified_package, check
from rag.attack_import import ROOT
from rag.manifest import canonical_hash
from rag.model_lock import lock_digest
from rag.vector import DIMENSIONS, MODEL, Embedder, validate_vector

COLLECTION = "soc_attack20_1_bge_chunks_v1"
INDEX_VERSION = "official_attack20_1_chunks_v1"


def payloads(package):
    return [{**chunk, "index_version": INDEX_VERSION, "embedding_model": MODEL,
             "embedding_lock_sha256": lock_digest(), "chunk_package_sha256": canonical_hash(package),
             "source_commit": package["source_commit"], "review_status": "pending"}
            for chunk in package["chunks"]]


def verify(client, package):
    info = client.get_collection(COLLECTION)
    config = info.config.params.vectors
    if not isinstance(config, models.VectorParams) or config.size != DIMENSIONS or config.distance != models.Distance.COSINE:
        raise ValueError("Official staging collection configuration mismatch")
    expected = payloads(package)
    if client.count(COLLECTION, exact=True).count != len(expected):
        raise ValueError("Official staging collection count mismatch")
    records = client.retrieve(COLLECTION, ids=[p["chunk_id"] for p in expected], with_payload=True, with_vectors=True)
    actual = {str(record.id): record for record in records}
    if len(actual) != len(expected):
        raise ValueError("Missing official staging points")
    for payload in expected:
        record = actual[payload["chunk_id"]]
        if record.payload != payload:
            raise ValueError("Official staging payload mismatch")
        validate_vector(record.vector)
    return {"collection": COLLECTION, "verified": True, "points": len(expected),
            "chunk_package_sha256": canonical_hash(package), "embedding_lock_sha256": lock_digest(),
            "runtime_selected": False, "approval_granted": False}


def ingest(client, package, embedder):
    if embedder.lock_sha256 != lock_digest():
        raise ValueError("Embedder lock mismatch")
    # Existing collections must already match. No overwrite or deletion repair.
    if client.collection_exists(COLLECTION):
        return verify(client, package)
    vectors = embedder.documents([chunk["text"] for chunk in package["chunks"]])
    expected = payloads(package)
    if len(vectors) != len(expected):
        raise ValueError("Embedding count mismatch")
    for vector in vectors:
        validate_vector(vector)
    points = [models.PointStruct(id=payload["chunk_id"], vector=vector, payload=payload)
              for payload, vector in zip(expected, vectors)]
    client.create_collection(COLLECTION, vectors_config=models.VectorParams(size=DIMENSIONS, distance=models.Distance.COSINE))
    client.upsert(COLLECTION, points=points, wait=True)
    return verify(client, package)


def main():
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["ingest", "verify"])
    args = parser.parse_args()
    try:
        package = verified_package()
        load_dotenv(ROOT / ".env")
        from rag.qdrant_connection import configured_client
        client = configured_client(timeout=10)
        try:
            if args.command == "ingest":
                report = check()
                if not report["all_chunks_fit"]:
                    raise ValueError("Chunk token limit exceeded")
                result = ingest(client, package, Embedder())
            else:
                result = verify(client, package)
        finally:
            client.close()
    except Exception:
        parser.exit(1, "Official index operation failed; check local services, pinned inputs and collection consistency. No automatic repair or runtime switch performed.\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
