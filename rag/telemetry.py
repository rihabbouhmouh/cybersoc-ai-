"""Opt-in local tool telemetry. Not an immutable audit log or external exporter."""
import argparse
import hashlib
import json
import os
import logging
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from time import perf_counter
from typing import Literal, Annotated
from uuid import uuid4

import portalocker
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ROOT = Path(__file__).resolve().parents[1]
EVENT_PATH = ROOT / ".cache/tool_telemetry/events.jsonl"
MAX_LOG_BYTES = 10_000_000
CODES = frozenset({"INVALID_RETRIEVAL_REQUEST", "INVALID_TOOL_MODE", "RETRIEVAL_TIMEOUT",
    "RETRIEVAL_UNAVAILABLE", "RETRIEVAL_VALIDATION_FAILED", "RETRIEVAL_CONFIGURATION_ERROR",
    "RETRIEVAL_INTERNAL_ERROR", "INVALID_ENRICHMENT_REQUEST", "TI_OFFLINE_MISS", "TI_DISABLED",
    "TI_NOT_FOUND", "TI_RATE_LIMITED", "TI_UNAVAILABLE", "TI_VALIDATION_FAILED", "TI_TIMEOUT",
    "TI_INTERNAL_ERROR", "TOOL_EXCEPTION", "UNCLASSIFIED_ERROR"})


def fingerprint(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest() if value is not None else None


Hash = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class ToolEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    event_version: Literal["1.0"] = "1.0"
    event_id: str = Field(min_length=1, max_length=100)
    occurred_at: datetime
    tool: Literal["retrieval", "threat_intelligence"]
    mode: Literal["unknown", "no_rag", "vector", "graph", "hybrid", "offline", "live"]
    outcome: Literal["success", "error", "exception"]
    error_code: str | None = None
    duration_ms: float = Field(ge=0, allow_inf_nan=False)
    request_id_sha256: Hash | None = None
    incident_id_sha256: Hash | None = None
    correlation_id_sha256: Hash | None = None
    trace_id_sha256: Hash | None = None
    evidence_count: int = Field(ge=0, le=50)
    evidence_id_sha256: list[Hash] = Field(max_length=50)

    @field_validator("occurred_at")
    @classmethod
    def utc_only(cls, value):
        if value.utcoffset() is None or value.utcoffset().total_seconds() != 0:
            raise ValueError("Telemetry timestamps must be UTC")
        return value

    @model_validator(mode="after")
    def consistent_event(self):
        if self.error_code is not None and self.error_code not in CODES:
            raise ValueError("Unknown local telemetry error code")
        if (self.outcome == "success") != (self.error_code is None):
            raise ValueError("Inconsistent event status")
        if self.evidence_count != len(self.evidence_id_sha256):
            raise ValueError("Inconsistent evidence count")
        return self


def append_event(event):
    # Only a fixed project-local path; never a model/request-selected destination.
    EVENT_PATH.resolve().relative_to(ROOT.resolve())
    EVENT_PATH.parent.mkdir(parents=True, exist_ok=True)
    line = event.model_dump_json() + "\n"
    with portalocker.Lock(str(EVENT_PATH), mode="a", encoding="utf-8", timeout=1) as stream:
        if EVENT_PATH.stat().st_size + len(line.encode("utf-8")) > MAX_LOG_BYTES:
            raise OSError("Local telemetry capacity reached")
        stream.write(line)
        stream.flush()


def observe(tool, request_model):
    def decorate(operation):
        @wraps(operation)
        def wrapped(request_json, *args, **kwargs):
            if os.getenv("CYBERSOC_TOOL_TELEMETRY", "0") != "1":
                return operation(request_json, *args, **kwargs)
            started = perf_counter()
            response, exception = None, False
            try:
                response = operation(request_json, *args, **kwargs)
                return response
            except Exception:
                exception = True
                raise
            finally:
                duration = (perf_counter() - started) * 1000
                try:
                    request = None
                    if isinstance(request_json, str) and len(request_json) <= 20_000:
                        try:
                            request = request_model.model_validate_json(request_json)
                        except ValueError:
                            pass
                    data = json.loads(response) if response is not None else {}
                    code = "TOOL_EXCEPTION" if exception else data.get("error", {}).get("code")
                    if "error" in data and code is None:
                        code = "UNCLASSIFIED_ERROR"
                    if code is not None and code not in CODES:
                        code = "UNCLASSIFIED_ERROR"
                    outcome = "exception" if exception else "error" if code else "success"
                    result = data.get("result", {})
                    evidence = result.get("evidence", [])
                    ids = [row["evidence_id"] for row in evidence]
                    if "record" in result:
                        ids = [result["record"]["cve_id"]]
                    event = ToolEvent(event_id=str(uuid4()), occurred_at=datetime.now(timezone.utc),
                        tool=tool, mode=request.mode if request else "unknown", outcome=outcome,
                        error_code=code, duration_ms=duration, evidence_count=len(ids),
                        evidence_id_sha256=[fingerprint(value) for value in ids],
                        **{name + "_sha256": fingerprint(getattr(request, name)) if request else None
                           for name in ("request_id", "incident_id", "correlation_id", "trace_id")})
                    append_event(event)
                except Exception:
                    # Read-only tool behavior is preserved, but loss is not silent.
                    logging.getLogger("cybersoc.tool_telemetry").warning("Local tool telemetry could not be persisted")
        return wrapped
    return decorate


def summarize(path=EVENT_PATH):
    path = Path(path)
    if not path.exists():
        return {"event_count": 0, "groups": []}
    if path.stat().st_size > MAX_LOG_BYTES:
        raise ValueError("Telemetry log exceeds local summary capacity")
    rows = [ToolEvent.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    if len(rows) > 10_000:
        raise ValueError("Telemetry event count exceeds local summary capacity")
    groups = {}
    for row in rows:
        key = (row.tool, row.mode, row.outcome, row.error_code)
        groups.setdefault(key, []).append(row.duration_ms)
    def percentile(values, fraction):
        ordered = sorted(values)
        position = (len(ordered) - 1) * fraction
        lower = int(position)
        upper = min(lower + 1, len(ordered) - 1)
        return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)
    return {"event_count": len(rows), "groups": [
        {"tool": key[0], "mode": key[1], "outcome": key[2], "error_code": key[3],
         "count": len(durations), "duration_p50_ms": percentile(durations, .5),
         "duration_p95_ms": percentile(durations, .95)}
        for key, durations in sorted(groups.items(), key=lambda item: str(item[0]))]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        text = json.dumps(summarize(), indent=2) + "\n"
    except (ValueError, OSError):
        print(json.dumps({"error": {"code": "LOCAL_TELEMETRY_UNAVAILABLE", "message": "Local telemetry could not be summarized"}}))
        raise SystemExit(1)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text, end="")


if __name__ == "__main__":
    main()
