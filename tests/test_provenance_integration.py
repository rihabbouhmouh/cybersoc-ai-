"""Integration boundary: truthful source states survive the shared Evidence alias.

OpenAPI/type generation alone cannot enforce these cross-field Python validators.
Keep the matrix when reviewing Student 4's generated artifacts.
"""
import hashlib
import json

import pytest
from pydantic import ValidationError

from contracts.models import Evidence as BackendEvidence
from rag.contracts import Evidence, EvidenceProvenance


OFFICIAL_KINDS = (
    "official_attack_excerpt", "official_attack_relationship",
    "official_vulnerability_excerpt", "official_cve_cwe_relationship",
)


def provenance(kind="project_authored_summary"):
    return {
        "source_url": "https://attack.mitre.org/techniques/T1110/",
        "content_kind": kind, "corpus_version": "integration-fixture-only",
        "content_sha256": hashlib.sha256(b"Synthetic evidence").hexdigest(),
        "manifest_sha256": "a" * 64,
        "review_status": "development_source_checked" if kind == "project_authored_summary" else "pending_source_review",
        "validation_status": "manifest_matched" if kind == "project_authored_summary" else "pinned_snapshot_matched",
        "reviewed_on": "2026-12-03" if kind == "project_authored_summary" else None,
    }


def evidence(metadata):
    data = {"evidence_id": "fixture-source-id", "source_type": "mitre", "source_ref": "T1110",
            "text_excerpt": "Synthetic evidence", "score": 0.5, "retrieved_at": "2026-12-03T12:00:00Z"}
    if metadata is not None:
        data["provenance"] = metadata
    return data


@pytest.mark.parametrize("kind", ("project_authored_summary", *OFFICIAL_KINDS))
def test_shared_backend_evidence_preserves_complete_valid_source_state(kind):
    assert BackendEvidence is Evidence
    source = evidence(provenance(kind))
    parsed = BackendEvidence.model_validate_json(json.dumps(source))
    assert parsed.model_dump(mode="json")["provenance"] == source["provenance"]
    assert BackendEvidence.model_validate_json(parsed.model_dump_json()) == parsed


@pytest.mark.parametrize("kind", OFFICIAL_KINDS)
@pytest.mark.parametrize("change", ["review_status", "validation_status", "reviewed_on"])
def test_pinned_official_content_cannot_claim_independent_or_development_review(kind, change):
    metadata = provenance(kind)
    metadata[change] = {"review_status": "development_source_checked",
                        "validation_status": "manifest_matched", "reviewed_on": "2026-12-03"}[change]
    with pytest.raises(ValidationError):
        BackendEvidence.model_validate_json(json.dumps(evidence(metadata)))


@pytest.mark.parametrize("kind", OFFICIAL_KINDS)
def test_official_pending_date_may_be_omitted_or_null(kind):
    metadata = provenance(kind)
    assert EvidenceProvenance.model_validate(metadata).reviewed_on is None
    metadata.pop("reviewed_on")
    assert EvidenceProvenance.model_validate(metadata).reviewed_on is None


@pytest.mark.parametrize("change", ["missing_date", "null_date", "pending_review", "pinned_only", "bad_date"])
def test_authored_development_summary_requires_existing_review_state_and_calendar_date(change):
    metadata = provenance()
    if change == "missing_date":
        metadata.pop("reviewed_on")
    else:
        key, value = {"null_date": ("reviewed_on", None), "pending_review": ("review_status", "pending_source_review"),
                      "pinned_only": ("validation_status", "pinned_snapshot_matched"),
                      "bad_date": ("reviewed_on", "2026-02-30")}[change]
        metadata[key] = value
    with pytest.raises(ValidationError):
        BackendEvidence.model_validate_json(json.dumps(evidence(metadata)))


@pytest.mark.parametrize("change", ["text", "source_ref", "credential_url"])
def test_evidence_cannot_keep_provenance_after_changing_its_content_or_source(change):
    data = evidence(provenance())
    if change == "text":
        data["text_excerpt"] += " changed"
    elif change == "source_ref":
        data["source_ref"] = "T1566"
    else:
        data["provenance"]["source_url"] = "https://user:secret@attack.mitre.org/techniques/T1110/"
    with pytest.raises(ValidationError):
        BackendEvidence.model_validate_json(json.dumps(data))


def test_legacy_evidence_without_provenance_remains_supported():
    parsed = BackendEvidence.model_validate_json(json.dumps(evidence(None)))
    assert parsed.provenance is None
    assert "provenance" not in parsed.model_dump(mode="json")
