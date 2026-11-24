"""JSON tool with an application-owned total process deadline."""
import subprocess
import os
import sys
from pathlib import Path
from uuid import uuid4

from pydantic import TypeAdapter, ValidationError
from rag.telemetry import observe

from threat_intel.contracts import (EnrichmentRequest, EnrichmentResult, EnrichmentError,
    IntelErrorBody, IntelErrorDetails, EnrichmentToolResult)

RESULT_ADAPTER = TypeAdapter(EnrichmentToolResult)


def error_result(request, code, message, retryable=False, retry_after=None):
    return EnrichmentError(correlation_id=request.correlation_id if request else str(uuid4()),
        trace_id=request.trace_id if request else None,
        error=IntelErrorBody(code=code, message=message, retryable=retryable,
            details=IntelErrorDetails(request_id=request.request_id if request else None,
                incident_id=request.incident_id if request else None, retry_after_seconds=retry_after)))


@observe("threat_intelligence", EnrichmentRequest)
def threat_intelligence_tool(request_json: str, *, deadline_seconds=30) -> str:
    if not .01 <= deadline_seconds <= 120:
        raise ValueError("Tool deadline must be between .01 and 120 seconds")
    try:
        if not isinstance(request_json, str) or len(request_json) > 5000:
            raise ValueError("Invalid input length")
        request = EnrichmentRequest.model_validate_json(request_json)
    except (ValueError, ValidationError):
        return error_result(None, "INVALID_ENRICHMENT_REQUEST", "Enrichment request failed validation").model_dump_json(exclude_none=True)
    try:
        worker = subprocess.run([sys.executable, "-m", "threat_intel.worker"],
            input=request.model_dump_json(), text=True, encoding="utf-8", capture_output=True,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            shell=False, cwd=Path(__file__).resolve().parents[1], timeout=deadline_seconds, check=False)
        if worker.returncode != 0 or not isinstance(worker.stdout, str) or len(worker.stdout) > 100_000:
            raise ValueError("Invalid worker output")
        result = RESULT_ADAPTER.validate_json(worker.stdout)
        if isinstance(result, EnrichmentResult):
            if result.model_dump(exclude={"result"}) != request.model_dump() or result.result.record.cve_id != request.cve_id:
                raise ValueError("Mismatched output")
            expected_kind = "project_authored_summary" if request.mode == "offline" else "live_cve_record"
            if result.result.record.content_kind != expected_kind:
                raise ValueError("Mismatched content kind")
        elif (result.correlation_id, result.trace_id, result.error.details.request_id, result.error.details.incident_id) != (
            request.correlation_id, request.trace_id, request.request_id, request.incident_id):
            raise ValueError("Mismatched error identity")
    except subprocess.TimeoutExpired:
        result = error_result(request, "TI_TIMEOUT", "Enrichment deadline exceeded", True)
    except OSError:
        result = error_result(request, "TI_UNAVAILABLE", "Enrichment worker could not start", True)
    except (ValueError, ValidationError):
        result = error_result(request, "TI_VALIDATION_FAILED", "Enrichment output failed validation")
    return result.model_dump_json(exclude_none=True)
