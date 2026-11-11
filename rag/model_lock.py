"""Pinned embedding artifacts. Runtime verification never downloads or approves files."""
import argparse
import hashlib
import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from rag.manifest import canonical_hash

ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = ROOT / "datasets/embedding_model_lock.json"
CACHE_DIR = ROOT / ".cache/embeddings"
FILES = {"config.json", "model_optimized.onnx", "special_tokens_map.json", "tokenizer.json", "tokenizer_config.json"}
PACKAGES = {"fastembed", "onnxruntime", "tokenizers", "huggingface-hub", "numpy"}


class Artifact(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    size_bytes: int = Field(gt=0, le=200_000_000)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class EmbeddingLock(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["1.0"]
    model_name: Literal["BAAI/bge-small-en-v1.5"]
    repository: Literal["qdrant/bge-small-en-v1.5-onnx-q"]
    revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    dimensions: Literal[384]
    runtime_versions: dict[str, str]
    files: dict[str, Artifact]

    @model_validator(mode="after")
    def fixed_file_and_package_set(self):
        if set(self.files) != FILES or set(self.runtime_versions) != PACKAGES:
            raise ValueError("Embedding lock must contain exactly the approved artifact/package names")
        if self.runtime_versions["fastembed"] != "0.4.2":
            raise ValueError("Pinned adapter is only validated with FastEmbed 0.4.2")
        return self


def load_lock(path=LOCK_PATH):
    if Path(path).stat().st_size > 100_000:
        raise ValueError("Embedding lock exceeds size limit")
    return EmbeddingLock.model_validate_json(Path(path).read_text(encoding="utf-8"))


def lock_digest(lock=None):
    return canonical_hash((lock or load_lock()).model_dump())


def snapshot_path(lock, cache_dir=CACHE_DIR):
    return Path(cache_dir) / ("models--" + lock.repository.replace("/", "--")) / "snapshots" / lock.revision


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_files(lock, cache_dir=CACHE_DIR):
    path = snapshot_path(lock, cache_dir)
    if not path.is_dir():
        raise ValueError("Pinned embedding snapshot is missing; run python -m rag.model_lock download")
    actual = {item.name for item in path.iterdir()}
    if actual != set(lock.files):
        raise ValueError("Pinned embedding snapshot has missing or unexpected files")
    for filename, expected in lock.files.items():
        item = path / filename
        try:
            # Hugging Face symlinks into the cache's blob store are permitted,
            # but resolving an artifact outside this cache is not.
            item.resolve().relative_to(Path(cache_dir).resolve())
        except ValueError:
            raise ValueError("Embedding artifact resolves outside the approved cache") from None
        if not item.is_file() or item.stat().st_size != expected.size_bytes or sha256_file(item) != expected.sha256:
            raise ValueError(f"Pinned embedding artifact failed verification: {filename}")
    return path


def verify_environment(lock):
    for package, expected in lock.runtime_versions.items():
        try:
            actual = version(package)
        except PackageNotFoundError:
            raise ValueError("Embedding runtime is incomplete; install requirements-vector.txt") from None
        if actual != expected:
            raise ValueError(f"Embedding runtime version mismatch: {package}; install requirements-vector.txt")


def download(lock, force=False):
    # Explicit operator path only; no model/tool-controlled source or revision.
    from huggingface_hub import snapshot_download
    verify_environment(lock)
    snapshot_download(repo_id=lock.repository, revision=lock.revision,
        allow_patterns=sorted(lock.files), cache_dir=str(CACHE_DIR),
        endpoint="https://huggingface.co", token=False, force_download=force, max_workers=2)
    return verify_files(lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["verify", "download"], nargs="?", default="verify")
    parser.add_argument("--force", action="store_true", help="Explicitly redownload the pinned files")
    args = parser.parse_args()
    if args.force and args.command != "download":
        parser.error("--force is only valid for download")
    lock = load_lock()
    verify_environment(lock)
    if args.command == "download":
        download(lock, args.force)
    else:
        verify_files(lock)
    print(json.dumps({"verified": True, "repository": lock.repository, "revision": lock.revision,
                      "file_count": len(lock.files), "lock_sha256": lock_digest(lock)}, indent=2))


if __name__ == "__main__":
    main()
