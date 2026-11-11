import os

import pytest
from pydantic import ValidationError

from rag.model_lock import load_lock, verify_files, snapshot_path, verify_environment, sha256_file


def fake_snapshot(tmp_path):
    lock = load_lock()
    path = snapshot_path(lock, tmp_path)
    path.mkdir(parents=True)
    files = {}
    for name in lock.files:
        artifact = path / name
        artifact.write_bytes(b"synthetic test artifact")
        files[name] = {"size_bytes": artifact.stat().st_size, "sha256": sha256_file(artifact)}
    data = lock.model_dump() | {"files": files}
    return type(lock).model_validate(data), path


def test_all_artifacts_are_verified_offline(tmp_path):
    lock, path = fake_snapshot(tmp_path)
    assert verify_files(lock, tmp_path) == path


@pytest.mark.parametrize("mutation", ["missing", "modified", "extra"])
def test_missing_changed_and_extra_files_are_rejected(tmp_path, mutation):
    lock, path = fake_snapshot(tmp_path)
    target = path / "config.json"
    if mutation == "missing":
        target.unlink()
    elif mutation == "modified":
        original_size = target.stat().st_size
        target.write_bytes(b"x" * original_size)  # Same size cannot bypass SHA-256.
    else:
        (path / "unreviewed_config.json").write_text("{}")
    with pytest.raises(ValueError):
        verify_files(lock, tmp_path)


def test_lock_rejects_unpinned_revisions_and_path_traversal():
    lock = load_lock()
    with pytest.raises(ValidationError):
        type(lock).model_validate(lock.model_dump() | {"revision": "main"})
    files = lock.model_dump()["files"]
    files["../outside.json"] = files.pop("config.json")
    with pytest.raises(ValidationError):
        type(lock).model_validate(lock.model_dump() | {"files": files})


def test_runtime_version_mismatch_is_explicit(monkeypatch):
    lock = load_lock()
    monkeypatch.setattr("rag.model_lock.version", lambda package: "unexpected-version")
    with pytest.raises(ValueError, match="version mismatch"):
        verify_environment(lock)


def test_loaded_model_cannot_silently_use_a_replaced_lock(monkeypatch):
    from rag.vector import VectorStore, load_seed
    from tests.test_vector import TestEmbedder
    store = VectorStore(None, TestEmbedder())
    monkeypatch.setattr("rag.vector.lock_digest", lambda: "new-reviewed-version")
    with pytest.raises(ValueError, match="restart"):
        store.ingest(load_seed())


def test_vector_rejects_missing_embedding_pin_metadata():
    from contextlib import closing
    from qdrant_client import QdrantClient
    from rag.vector import VectorStore, load_seed
    from rag.manifest import load_manifest
    from tests.test_vector import TestEmbedder
    with closing(QdrantClient(":memory:")) as client:
        store = VectorStore(client, TestEmbedder())
        store.ingest(load_seed())
        point = client.scroll(store.collection, limit=1)[0][0]
        client.delete_payload(store.collection, keys=["embedding_lock_sha256"], points=[point.id])
        with pytest.raises(ValueError, match="embedding lock"):
            store.validate_index(load_seed(), load_manifest())


@pytest.mark.skipif(os.getenv("CYBERSOC_EMBEDDING_INTEGRATION") != "1", reason="Opt-in cached embedding integration")
def test_pinned_runtime_has_no_download_fallback(monkeypatch):
    from fastembed.common.model_management import ModelManagement
    from rag.vector import Embedder
    def fail(*args, **kwargs):
        pytest.fail("Runtime tried the default artifact downloader")
    monkeypatch.setattr(ModelManagement, "download_model", fail)
    monkeypatch.setattr("huggingface_hub.snapshot_download", fail)
    embedder = Embedder()
    assert len(embedder.query("password guessing")) == 384
    with pytest.raises(ValueError, match="Parallel"):
        embedder.model.model._get_worker_class()
