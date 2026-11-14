"""Read-only JSON tool entry points for Student 2; no LangGraph dependency.

Each call runs a fixed local worker in a subprocess so a deadline can stop the
retrieval process, rather than leaving an abandoned model/database thread alive.
"""
import subprocess
import os
import sys
from uuid import uuid4

from pydantic import TypeAdapter, ValidationError

from rag.contracts import RetrievalRequest, RetrievalResult
from rag.tool_contracts import ToolError, ToolErrorBody, ToolErrorDetails, ToolResult
from rag.telemetry import observe

RESULT_ADAPTER = TypeAdapter(ToolResult)


def error_result(request, code, message, retryable=False):
    return ToolError(
        correlation_id=request.correlation_id if request else str(uuid4()),
        trace_id=request.trace_id if request else None,
        error=ToolErrorBody(code=code, message=message, retryable=retryable,
            details=ToolErrorDetails(request_id=request.request_id if request else None,
                                     incident_id=request.incident_id if request else None)))


@observe("retrieval", RetrievalRequest)
def call_tool(request_json: str, *, allowed_modes=("no_rag", "vector", "graph", "hybrid"),
              deadline_seconds: float = 30) -> str:
    """Return canonical RetrievalResult or sanitized ToolError JSON.

    allowed_modes/deadline are application configuration, not model-controlled
    tool arguments. No queries, credentials or exception strings enter errors.
    """
    if not .01 <= deadline_seconds <= 120:
        raise ValueError("Tool deadline must be between .01 and 120 seconds")
    try:
        if not isinstance(request_json, str) or len(request_json) > 20_000:
            raise ValueError("Request exceeds tool input limit")
        request = RetrievalRequest.model_validate_json(request_json)
    except (ValidationError, ValueError):
        return error_result(None, "INVALID_RETRIEVAL_REQUEST", "Retrieval request failed validation").model_dump_json(exclude_none=True)
    if request.mode not in allowed_modes:
        return error_result(request, "INVALID_TOOL_MODE", "Mode is not allowed for this tool").model_dump_json(exclude_none=True)

    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    try:
        completed = subprocess.run(
            [sys.executable, "-m", "rag.tool_worker"], input=request.model_dump_json(),
            text=True, encoding="utf-8", capture_output=True, shell=False,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            cwd=root, timeout=deadline_seconds, check=False)
        if completed.returncode != 0 or not isinstance(completed.stdout, str) or len(completed.stdout) > 1_000_000:
            result = error_result(request, "RETRIEVAL_INTERNAL_ERROR", "Retrieval worker failed")
        else:
            result = RESULT_ADAPTER.validate_json(completed.stdout)
            if isinstance(result, RetrievalResult):
                if result.model_dump(exclude={"result"}) != request.model_dump() or len(result.result.evidence) > request.top_k:
                    raise ValueError("Worker returned a mismatched result")
                if any(not request.filters.matches(e.source_type, e.source_ref) or
                       (request.include_provenance and e.provenance is None) for e in result.result.evidence):
                    raise ValueError("Worker violated filters or omitted requested provenance")
            elif (result.correlation_id, result.trace_id, result.error.details.request_id,
                  result.error.details.incident_id) != (request.correlation_id, request.trace_id,
                                                       request.request_id, request.incident_id):
                raise ValueError("Worker returned a mismatched error")
    except subprocess.TimeoutExpired:
        # subprocess.run kills and reaps its child on timeout; no silent fallback.
        result = error_result(request, "RETRIEVAL_TIMEOUT", "Retrieval deadline exceeded", True)
    except OSError:
        result = error_result(request, "RETRIEVAL_UNAVAILABLE", "Retrieval worker could not start", True)
    except (ValidationError, ValueError):
        result = error_result(request, "RETRIEVAL_VALIDATION_FAILED", "Retrieval output failed validation")
    return result.model_dump_json(exclude_none=True)


def rag_tool(request_json: str, *, deadline_seconds: float = 30) -> str:
    """RAG role: No-RAG, Vector-RAG or Hybrid-RAG; accepts RetrievalRequest JSON."""
    return call_tool(request_json, allowed_modes=("no_rag", "vector", "hybrid"), deadline_seconds=deadline_seconds)


def knowledge_graph_tool(request_json: str, *, deadline_seconds: float = 30) -> str:
    """Knowledge Graph role: graph-only retrieval; never accepts raw Cypher."""
    return call_tool(request_json, allowed_modes=("graph",), deadline_seconds=deadline_seconds)
