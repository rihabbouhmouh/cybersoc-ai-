"""Proposed tool error envelope using the team's existing standard error shape."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from rag.contracts import RetrievalResult


class ToolErrorDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    request_id: str | None = None
    incident_id: str | None = None


class ToolErrorBody(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    code: Literal["INVALID_RETRIEVAL_REQUEST", "INVALID_TOOL_MODE", "RETRIEVAL_TIMEOUT",
                  "RETRIEVAL_UNAVAILABLE", "RETRIEVAL_VALIDATION_FAILED",
                  "RETRIEVAL_CONFIGURATION_ERROR", "RETRIEVAL_INTERNAL_ERROR"]
    message: str = Field(min_length=1)
    details: ToolErrorDetails
    retryable: bool


class ToolError(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal["1.0"] = "1.0"
    correlation_id: str = Field(min_length=1)
    trace_id: str | None = None
    error: ToolErrorBody


ToolResult = RetrievalResult | ToolError
