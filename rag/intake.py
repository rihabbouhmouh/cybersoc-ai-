"""Offline candidate inspection/quarantine. Never approves or ingests knowledge."""
import argparse
import hashlib
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from uuid import uuid4
from typing import Literal, Annotated

import portalocker
from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator

from rag.manifest import canonical_hash, load_manifest, manifest_digest
from rag.vector import KnowledgeDocument

ROOT = Path(__file__).resolve().parents[1]
QUARANTINE_ROOT = ROOT / ".cache/knowledge_quarantine"
MAX_BYTES = 100_000
SECRET_PATTERNS = (
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
    r"\bAKIA[A-Z0-9]{16}\b",
    r"(?i)\b(?:password|api[_-]?key|access[_-]?token|secret)\s*[:=]\s*['\"]?[^\s'\",;]{8,}",
)
INSTRUCTION_PATTERNS = (
    r"(?i)\bignore\s+(?:all\s+)?(?:previous|prior)\s+instructions\b",
    r"(?i)\b(?:reveal|disclose|print)\s+(?:the\s+)?(?:credentials|passwords?|secrets?|system\s+prompt)\b",
    r"(?im)^\s*(?:system|assistant)\s*:",
)


Hash = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Ref = Annotated[str, Field(pattern=r"^T[0-9]{4}$")]


class Inspection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    inspection_version: Literal["1.0"] = "1.0"
    valid_structure: bool
    classification: Literal["rejected", "blocked", "review_required", "known_records"]
    reason_codes: list[Literal["INVALID_CANDIDATE", "POTENTIAL_SECRET", "INSTRUCTION_LIKE_CONTENT", "UNREVIEWED_RECORD_CHANGE"]]
    input_sha256: Hash | None = None
    candidate_sha256: Hash | None = None
    document_hashes: dict[Ref, Hash] = Field(default_factory=dict, max_length=100)
    baseline_record_matches: int = Field(default=0, ge=0, le=100)
    review_manifest_sha256: Hash | None = None
    active_corpus_changed: Literal[False] = False
    approval_granted: Literal[False] = False

    @model_validator(mode="after")
    def consistent_state(self):
        if self.valid_structure:
            if not self.input_sha256 or not self.candidate_sha256 or not self.document_hashes or not self.review_manifest_sha256:
                raise ValueError("Valid inspection requires content fingerprints")
            if self.baseline_record_matches > len(self.document_hashes):
                raise ValueError("Invalid baseline match count")
            expected = "blocked" if "POTENTIAL_SECRET" in self.reason_codes else "review_required" if self.reason_codes else "known_records"
            if self.classification != expected:
                raise ValueError("Inconsistent inspection classification")
        elif self.classification != "rejected":
            raise ValueError("Invalid candidates must be rejected")
        return self


class PacketReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    packet_version: Literal["1.0"]
    packet_id: str = Field(pattern=r"^[a-f0-9]{64}-(?:metadata|public)$")
    staged_at: datetime
    content_retained: bool
    inspection: Inspection

    @field_validator("staged_at")
    @classmethod
    def utc_only(cls, value):
        if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
            raise ValueError("Staging timestamp must be UTC")
        return value


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _read(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Candidate exceeds limit")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicate_keys)
    if not isinstance(data, list) or not 1 <= len(data) <= 100:
        raise ValueError("Candidate must be a bounded document list")
    documents = [KnowledgeDocument.model_validate(row) for row in data]
    if len({doc.source_ref for doc in documents}) != len(documents):
        raise ValueError("Duplicate source reference")
    for doc in documents:
        if date.fromisoformat(doc.reviewed_on).isoformat() != doc.reviewed_on:
            raise ValueError("Invalid claimed review date")
    return raw, documents


def inspect_candidate(path):
    try:
        raw, documents = _read(path)
    except (ValueError, OSError, TypeError):
        return Inspection(valid_structure=False, classification="rejected", reason_codes=["INVALID_CANDIDATE"]), None
    manifest = load_manifest()
    rows = [doc.model_dump() for doc in documents]
    hashes = {doc.source_ref: canonical_hash(doc.model_dump()) for doc in documents}
    matches = sum(manifest.documents.get(ref) == digest for ref, digest in hashes.items())
    text = "\n".join(doc.text for doc in documents)
    reasons = []
    if any(re.search(pattern, text) for pattern in SECRET_PATTERNS):
        reasons.append("POTENTIAL_SECRET")
    if any(re.search(pattern, text) for pattern in INSTRUCTION_PATTERNS):
        reasons.append("INSTRUCTION_LIKE_CONTENT")
    if matches != len(documents):
        reasons.append("UNREVIEWED_RECORD_CHANGE")
    classification = "blocked" if "POTENTIAL_SECRET" in reasons else "review_required" if reasons else "known_records"
    return Inspection(valid_structure=True, classification=classification, reason_codes=reasons,
        input_sha256=hashlib.sha256(raw).hexdigest(), candidate_sha256=canonical_hash(rows),
        document_hashes=hashes, baseline_record_matches=matches,
        review_manifest_sha256=manifest_digest(manifest)), rows


def _root():
    root = QUARANTINE_ROOT.resolve()
    root.relative_to(ROOT.resolve())
    return root


def verify_packet(packet_id):
    if not re.fullmatch(r"[a-f0-9]{64}-(?:metadata|public)", packet_id):
        raise ValueError("Invalid quarantine packet ID")
    root = _root()
    packet = root / packet_id
    packet.resolve().relative_to(root)
    receipt_path = packet / "receipt.json"
    receipt_path.resolve().relative_to(packet.resolve())
    if receipt_path.stat().st_size > MAX_BYTES:
        raise ValueError("Packet receipt exceeds size limit")
    receipt = PacketReceipt.model_validate_json(receipt_path.read_text(encoding="utf-8"))
    inspection = receipt.inspection
    if receipt.packet_id != packet_id or inspection.input_sha256 != packet_id[:64]:
        raise ValueError("Receipt identity mismatch")
    if not inspection.valid_structure or inspection.active_corpus_changed or inspection.approval_granted:
        raise ValueError("Receipt does not describe an unapproved staged candidate")
    retained = receipt.content_retained
    if not isinstance(retained, bool) or retained != packet_id.endswith("-public"):
        raise ValueError("Invalid packet retention state")
    candidate = packet / "candidate.json"
    if retained:
        candidate.resolve().relative_to(packet.resolve())
        _, documents = _read(candidate)
        if any(re.search(pattern, doc.text) for pattern in SECRET_PATTERNS for doc in documents):
            raise ValueError("Retained content matches a potential-secret pattern")
        if canonical_hash([doc.model_dump() for doc in documents]) != inspection.candidate_sha256:
            raise ValueError("Retained candidate hash mismatch")
    elif candidate.exists():
        raise ValueError("Metadata-only packet unexpectedly contains content")
    return {"packet_id": packet_id, "consistent": True, "content_retained": retained,
            "content_integrity": "canonical_hash_matched" if retained else "not_retained",
            "current_manifest_matches_receipt": inspection.review_manifest_sha256 == manifest_digest(load_manifest()),
            "approval_granted": False, "active_corpus_changed": False}


def stage(path, *, retain_public_content=False):
    inspection, rows = inspect_candidate(path)
    if not inspection.valid_structure:
        return {"staged": False, "inspection": inspection.model_dump()}
    retained = retain_public_content and "POTENTIAL_SECRET" not in inspection.reason_codes
    packet_id = inspection.input_sha256 + ("-public" if retained else "-metadata")
    root = _root()
    root.mkdir(parents=True, exist_ok=True)
    destination = root / packet_id
    destination.resolve().relative_to(root)
    lock_path = root / ".stage.lock"
    lock_path.resolve().relative_to(root)
    with portalocker.Lock(str(lock_path), mode="a", timeout=1):
        if destination.exists():
            return {"staged": True, "created": False, "classification": inspection.classification,
                    "retention_refused": retain_public_content and not retained, **verify_packet(packet_id)}
        temporary = root / (".partial-" + uuid4().hex)
        temporary.mkdir()
        temporary.resolve().relative_to(root)
        receipt = {"packet_version": "1.0", "packet_id": packet_id,
            "staged_at": datetime.now(timezone.utc).isoformat(), "content_retained": retained,
            "inspection": inspection.model_dump()}
        (temporary / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        template = {"packet_id": packet_id, "decision": None, "reviewer_id": None, "rationale": None,
            "checks": {"source_accuracy": None, "secrets_removed": None,
                       "embedded_instructions_handled": None, "license_reuse": None},
            "note": "Operator review notes only; no automatic approval or manifest promotion"}
        (temporary / "review_template.json").write_text(json.dumps(template, indent=2) + "\n", encoding="utf-8")
        if retained:
            (temporary / "candidate.json").write_text(json.dumps(rows, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
        # Both resolved paths are verified inside the fixed workspace quarantine.
        temporary.rename(destination)
    return {"staged": True, "created": True, "classification": inspection.classification,
            "retention_refused": retain_public_content and not retained,
            **verify_packet(packet_id)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    inspection = sub.add_parser("inspect")
    inspection.add_argument("candidate", type=Path)
    staging = sub.add_parser("stage")
    staging.add_argument("candidate", type=Path)
    staging.add_argument("--retain-public-content", action="store_true",
                         help="Operator asserts content is public; potential-secret matches still prevent retention")
    verification = sub.add_parser("verify")
    verification.add_argument("packet_id")
    args = parser.parse_args()
    try:
        if args.command == "inspect":
            result = inspect_candidate(args.candidate)[0].model_dump()
            failed = result["classification"] in ("blocked", "rejected")
        elif args.command == "stage":
            result = stage(args.candidate, retain_public_content=args.retain_public_content)
            failed = not result["staged"] or result.get("classification") == "blocked"
        else:
            result, failed = verify_packet(args.packet_id), False
    except (ValueError, OSError, KeyError, TypeError, portalocker.exceptions.LockException):
        result, failed = {"error": {"code": "INTAKE_OPERATION_FAILED", "message": "Candidate intake failed; inspect local inputs and packet consistency"}}, True
    print(json.dumps(result, indent=2))
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
