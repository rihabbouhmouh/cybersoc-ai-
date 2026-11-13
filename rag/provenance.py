"""Metadata comes from the verified document/manifest, never model assertions."""
import hashlib

from rag.contracts import EvidenceProvenance
from rag.manifest import manifest_digest


def build_provenance(document, manifest):
    return EvidenceProvenance(source_url=document.source_url, content_kind=document.content_kind,
        corpus_version=manifest.corpus_version, content_sha256=hashlib.sha256(document.text.encode()).hexdigest(),
        manifest_sha256=manifest_digest(manifest), review_status=manifest.review_scope,
        validation_status="manifest_matched", reviewed_on=document.reviewed_on)
