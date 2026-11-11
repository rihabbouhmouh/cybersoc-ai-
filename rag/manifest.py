"""Local development trust gate. Repository review protects this file, not magic hashes."""
import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "datasets/knowledge_manifest.json"


def canonical_hash(value):
    """Independent of JSON indentation, line endings and mapping key order."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


class KnowledgeManifest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["1.0"]
    corpus_version: str = Field(min_length=1)
    review_scope: Literal["development_source_checked"]
    documents: dict[str, str]
    corpus_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    graph_fixture_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


def load_manifest(path=None):
    path = Path(path) if path is not None else MANIFEST_PATH
    if path.stat().st_size > 100_000:
        raise ValueError("Review manifest exceeds size limit")
    result = KnowledgeManifest.model_validate_json(path.read_text(encoding="utf-8"))
    if not 1 <= len(result.documents) <= 100:
        raise ValueError("Review manifest has an invalid document count")
    if any(len(value) != 64 or any(c not in "0123456789abcdef" for c in value) for value in result.documents.values()):
        raise ValueError("Review manifest contains an invalid document hash")
    return result


def manifest_digest(manifest):
    return canonical_hash(manifest.model_dump())


def verify_document(document, manifest):
    if manifest.documents.get(document.source_ref) != canonical_hash(document.model_dump()):
        raise ValueError("Document is not in the reviewed manifest or has changed")


def verify_documents(documents):
    manifest = load_manifest()
    if len(documents) != len(manifest.documents) or {d.source_ref for d in documents} != set(manifest.documents):
        raise ValueError("Corpus does not match the reviewed document set")
    for document in documents:
        verify_document(document, manifest)
    rows = sorted([doc.model_dump() for doc in documents], key=lambda row: row["source_ref"])
    if canonical_hash(rows) != manifest.corpus_sha256:
        raise ValueError("Corpus review hash mismatch")
    return manifest


def verify_graph_fixture(fixture):
    manifest = load_manifest()
    if canonical_hash(fixture.model_dump()) != manifest.graph_fixture_sha256:
        raise ValueError("Graph fixture is not the reviewed version")
    return manifest
