"""Proposed Student 3 enrichment contract; not a change to retrieval contracts."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from rag.contracts import Contract

BASE_URL = "https://cveawg.mitre.org/api/cve/"


class EnrichmentRequest(Contract):
    request_id: str = Field(min_length=1, max_length=200)
    incident_id: str = Field(min_length=1, max_length=200)
    cve_id: str = Field(pattern=r"^CVE-[0-9]{4}-[0-9]{4,19}$")
    mode: Literal["offline", "live"] = "offline"


class IntelRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    cve_id: str = Field(pattern=r"^CVE-[0-9]{4}-[0-9]{4,19}$")
    state: Literal["PUBLISHED", "REJECTED"]
    title: str = Field(min_length=1, max_length=500)
    description: str = Field(min_length=1, max_length=16000)
    source_url: str
    content_kind: Literal["project_authored_summary", "live_cve_record"]
    source_checked_on: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    fetched_at: datetime
    source_updated_at: datetime | None = None
    raw_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")

    @field_validator("fetched_at", "source_updated_at")
    @classmethod
    def utc_only(cls, value):
        if value is not None and (value.utcoffset() is None or value.utcoffset().total_seconds() != 0):
            raise ValueError("Timestamps must have UTC timezone")
        return value

    @model_validator(mode="after")
    def fixed_source(self):
        if self.source_url != BASE_URL + self.cve_id:
            raise ValueError("Source must be the fixed CVE record endpoint")
        return self


class IntelResultBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    record: IntelRecord
    cache_hit: bool


class EnrichmentResult(EnrichmentRequest):
    result: IntelResultBody


class IntelErrorDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: str | None = None
    incident_id: str | None = None
    retry_after_seconds: int | None = Field(default=None, ge=0, le=86400)


class IntelErrorBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    code: Literal["INVALID_ENRICHMENT_REQUEST", "TI_OFFLINE_MISS", "TI_DISABLED", "TI_NOT_FOUND",
                  "TI_RATE_LIMITED", "TI_UNAVAILABLE", "TI_VALIDATION_FAILED", "TI_TIMEOUT", "TI_INTERNAL_ERROR"]
    message: str
    retryable: bool
    details: IntelErrorDetails


class EnrichmentError(Contract):
    error: IntelErrorBody


EnrichmentToolResult = EnrichmentResult | EnrichmentError
