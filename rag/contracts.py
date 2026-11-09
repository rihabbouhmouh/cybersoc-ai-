"""Proposed local adapter for agreement section 6.4; pending team review.

No public HTTP endpoint is introduced here. Retrieved text is untrusted data.
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["1.0"] = "1.0"
    correlation_id: str = Field(min_length=1, max_length=200)
    trace_id: str | None = None


class RetrievalRequest(Contract):
    request_id: str = Field(min_length=1, max_length=200)
    incident_id: str = Field(min_length=1, max_length=200)
    query: str = Field(min_length=1, max_length=8000)
    mode: Literal["no_rag", "vector", "graph", "hybrid"]
    top_k: int = Field(default=5, ge=1, le=50)


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    evidence_id: str = Field(min_length=1)
    source_type: str = Field(min_length=1)
    source_ref: str = Field(min_length=1)
    text_excerpt: str = Field(min_length=1, max_length=16000)
    score: float = Field(ge=0, le=1, allow_inf_nan=False)
    retrieved_at: datetime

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
