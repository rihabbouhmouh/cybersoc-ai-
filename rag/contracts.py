"""Proposed local adapter for agreement section 6.4; pending team review.

No public HTTP endpoint is introduced here. Retrieved text is untrusted data.
"""
from datetime import datetime
from datetime import date
from typing import Literal
from typing import Annotated
from urllib.parse import urlsplit
import hashlib

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator, model_serializer


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["1.0"] = "1.0"
    correlation_id: str = Field(min_length=1, max_length=200)
    trace_id: str | None = None


SourceRef = Annotated[str, Field(min_length=1, max_length=200)]


class RetrievalFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_types: list[Literal["mitre", "cve", "soc_log", "threat_intel"]] | None = Field(default=None, max_length=20)
    source_refs: list[SourceRef] | None = Field(default=None, max_length=50)

    @model_validator(mode="after")
    def unique_values(self):
        for values in (self.source_types, self.source_refs):
            if values is not None and len(values) != len(set(values)):
                raise ValueError("Filter values must be unique")
        return self

    def matches(self, source_type, source_ref):
        return ((self.source_types is None or source_type in self.source_types) and
                (self.source_refs is None or source_ref in self.source_refs))


class RetrievalRequest(Contract):
    request_id: str = Field(min_length=1, max_length=200)
    incident_id: str = Field(min_length=1, max_length=200)
    query: str = Field(min_length=1, max_length=8000)
    mode: Literal["no_rag", "vector", "graph", "hybrid"]
    top_k: int = Field(default=5, ge=1, le=50)
    filters: RetrievalFilters = Field(default_factory=RetrievalFilters)
    include_provenance: bool = False

    @model_serializer(mode="wrap")
    def preserve_legacy_shape(self, handler):
        data = handler(self)
        if self.filters.source_types is None and self.filters.source_refs is None:
            data.pop("filters", None)
        if not self.include_provenance:
            data.pop("include_provenance", None)
        return data


class EvidenceProvenance(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_url: str = Field(min_length=1, max_length=2048)
    content_kind: Literal["project_authored_summary", "official_attack_excerpt", "official_attack_relationship", "official_vulnerability_excerpt", "official_cve_cwe_relationship"]
    corpus_version: str = Field(min_length=1, max_length=100)
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    manifest_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    review_status: Literal["development_source_checked", "pending_source_review"]
    validation_status: Literal["manifest_matched", "pinned_snapshot_matched"]
    reviewed_on: str | None = None

    @model_validator(mode="after")
    def honest_review_state(self):
        if self.content_kind in ("official_attack_excerpt", "official_attack_relationship", "official_vulnerability_excerpt", "official_cve_cwe_relationship"):
            if (self.review_status, self.validation_status, self.reviewed_on) != (
                "pending_source_review", "pinned_snapshot_matched", None
            ):
                raise ValueError("Official preview requires pending review metadata")
        elif (self.review_status, self.validation_status) != ("development_source_checked", "manifest_matched") or self.reviewed_on is None:
            raise ValueError("Development summaries require existing review metadata")
        return self

    @field_validator("source_url")
    @classmethod
    def safe_source_url(cls, value):
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Source URL must be HTTPS without credentials")
        return value

    @field_validator("reviewed_on")
    @classmethod
    def calendar_date(cls, value):
        if value is None:
            return value
        if date.fromisoformat(value).isoformat() != value:
            raise ValueError("Review date must use YYYY-MM-DD")
        return value


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    evidence_id: str = Field(min_length=1)
    source_type: str = Field(min_length=1)
    source_ref: str = Field(min_length=1)
    text_excerpt: str = Field(min_length=1, max_length=16000)
    score: float = Field(ge=0, le=1, allow_inf_nan=False)
    retrieved_at: datetime
    provenance: EvidenceProvenance | None = None

    @model_validator(mode="after")
    def consistent_provenance(self):
        if self.provenance is not None:
            if self.provenance.content_sha256 != hashlib.sha256(self.text_excerpt.encode()).hexdigest():
                raise ValueError("Provenance content hash does not match evidence text")
            if self.source_type == "mitre" and self.provenance.source_url != f"https://attack.mitre.org/techniques/{self.source_ref}/":
                raise ValueError("Provenance URL does not match MITRE evidence source")
        return self

    @model_serializer(mode="wrap")
    def omit_unrequested_provenance(self, handler):
        data = handler(self)
        if self.provenance is None:
            data.pop("provenance", None)
        return data

    @field_validator("retrieved_at")
    @classmethod
    def require_utc(cls, value: datetime) -> datetime:
        if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
            raise ValueError("retrieved_at must be UTC with a timezone")
        return value


class EvidenceResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    evidence: list[Evidence]


class RetrievalResult(RetrievalRequest):
    # Preserve the agreement's echoed request fields and nested result.evidence.
    result: EvidenceResult
