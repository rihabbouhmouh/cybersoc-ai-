# Student 3 local status checks and tool telemetry

This adds operational hooks within Student 3's module. Retrieval/enrichment inputs,
success/error JSON, HTTP APIs, datasets, graph schema and model lock are unchanged.
It does not deploy Prometheus, Loki, MLflow, Grafana or another member's services.

## Check the module independently

With Docker Desktop and the existing containers running:

```powershell
.\.venv\Scripts\python.exe -m rag.status
```

Expected: ready=true and seven passed components: corpus/fixture review gate,
embedding artifacts/runtime, No-RAG tool, vector retrieval, graph retrieval, hybrid
tool and offline CVE tool. The filtered evidence checks require T1110 and requested
provenance. The status command is read-only: no service start, ingestion, model
download or live CVE lookup. It uses your configured database endpoints and private
environment without printing credentials or raw exception details.

On failure it records the component and CHECK_FAILED, continues other checks, and
exits nonzero. Use the component's setup/verify command to investigate locally.
It assumes Python requirements are installed; it is not a dependency installer or
public health endpoint. Multiple reads/model startup can take time; do not scrape
it every second or equate it to full platform readiness. Inference/agent/UI/approval
integration, private incident authorization and production controls remain pending.

An optional --output path saves the sanitized report. The committed
evaluation/results/student3_status.json is a development smoke snapshot, not a
production health guarantee.

## Enable tool telemetry explicitly

```powershell
$env:CYBERSOC_TOOL_TELEMETRY = '1'
.\.venv\Scripts\python.exe -m rag.status
.\.venv\Scripts\python.exe -m rag.telemetry
$env:CYBERSOC_TOOL_TELEMETRY = '0'
```

This flag belongs to the application/process environment, not model-selected
arguments. The parent application must set/load it; adding it to .env alone is
not guaranteed to enable the parent wrapper. It defaults off and does not create
logs while disabled. No remote collector or network export is configured.

The fixed local destination is .cache/tool_telemetry/events.jsonl, ignored by Git.
The wrapper records once around retrieval call_tool (including rag_tool and
knowledge_graph_tool), or threat_intelligence_tool. Child workers do not record
duplicate wrapper events. Direct service calls used by some experiments/status
checks are not instrumented. The status command therefore generates tool events
for its No-RAG, hybrid and offline-CVE tool calls; direct vector/graph checks are
covered by the status result instead.

## Internal event contents and privacy

Worker timeouts remain prototype controls, not a strict wall-clock SLO. Python
notes that OS process creation cannot always be interrupted by its subprocess
timeout. Strict deployment-wide startup/termination supervision requires platform
controls; see the [Python subprocess documentation](https://docs.python.org/3/library/subprocess.html#subprocess.run).

Each versioned local event records a UTC timestamp/event UUID, tool name, mode,
success/error/exception, an allowlisted error code, elapsed tool duration and
evidence count. Request, incident, correlation, trace and evidence identifiers are
stored only as SHA-256 fingerprints. There are no query strings, filter values,
excerpts, prompts, descriptions, source URLs, raw tool bodies, credentials or
exception strings in these events. Existing tool responses still propagate their
original IDs; telemetry does not change that contract.

SHA-256 fingerprints are deterministic pseudonyms, not anonymous data: predictable
IDs may be guessed. Protect access and retention, and only use canonical opaque
IDs. Operators can compute the same fingerprint to correlate with known IDs;
these fields must not become high-cardinality Prometheus metric labels.

Duration includes tool validation, worker startup/model loading and retrieval, but
excludes event creation/persistence after the operation. It is not pure inference
latency or a load-test result. No TTFT/token metrics are invented for this module.

The local JSONL is append-oriented under a cross-process lock; it is not immutable,
signed, access-controlled by this code or a complete SOC/agent audit trail. An
operator can alter/delete it. The stream is capped at 10 MB with a bounded lock
wait and no automatic rotation/deletion policy. When persistence fails, a generic
operator warning is emitted and the read-only tool's result/exception is preserved.
This is best-effort prototype telemetry, not compliance-grade mandatory auditing.
Student 1 owns deployment retention, rotation, permissions, sinks and alerting.

## Summary and platform handoff

```powershell
.\.venv\Scripts\python.exe -m rag.telemetry --output .cache/tool_summary.json
```

The summary validates events, enforces size/count limits, and groups only by tool,
mode, outcome and known error code. It reports counts and observed p50/p95 tool
duration. Hashes/event IDs are not grouping labels. Invalid logs fail explicitly
with a sanitized CLI error; no raw invalid event is echoed. Small samples are
descriptive and cannot establish a performance SLO.

The committed evaluation/results/tool_telemetry_smoke.json demonstrates the local
summary only; it is not a benchmark. Event files and private IDs are not committed.

Student 1 can consume/adapt ToolEvent or replace the append sink with reviewed
platform instrumentation. This internal local event is not the frozen Kafka,
WebSocket or global incident-event envelope. Align trace mapping and metric names
with the shared telemetry agreement before integration. No network exporter,
permanent incident storage or full prompt logging is added here.

## Verification and push

Tests verify disabled logging, no response changes, no raw input/ID leakage,
sanitized errors, exception propagation, persistence failure behavior, bounded
summary labels and rejection of invalid logs. Existing retrieval/TI tests remain.
The full status command is separately exercised against the actual local services.

Verified for this checkpoint: 125 tests passed with live Neo4j and cached-model
integration enabled. The live status report passed all seven checks. An enabled
smoke run recorded three successful tool events (No-RAG, hybrid and offline CVE),
and the summary contained no raw IDs/input text. One initial full-suite run stalled
and was interrupted; the diagnostic full rerun and subsequent expanded full suite
completed successfully. No reproducible test failure was found.

Team note:

> Student 3 added opt-in local tool timing/outcome events and a read-only module
> status command. Public tool/API contracts are unchanged. No external telemetry
> service is deployed; raw queries/excerpts and raw IDs are not written to local
> events. Please review docs/Aya_tool_operations.md when wiring platform telemetry.

Suggested commit: `Add local tool telemetry and Student 3 status checks`.
Commit code/tests/docs and sanitized smoke summaries, never .env or event caches.

## Windows worker deadline follow-up

The final readiness run reproduced the earlier intermittent timeout stall.
subprocess.run with piped output could wait on handles inherited by the Windows
venv launcher's child after killing the launcher. The shared run_worker helper
now uses temporary file-backed streams and terminates the owned worker tree on
timeout/cancellation. Windows uses taskkill /PID <owned-pid> /T /F with no shell;
POSIX workers start in a separate session and their process group is terminated.
Only the worker tree is targeted. Public tool JSON, error codes and configured
deadline bounds are unchanged.

The work timeout excludes process startup and bounded cleanup (up to roughly
four additional seconds on the Windows fallback path). UTF-8 output is read with
the existing byte caps before decoding, and stderr is never returned. This is
process lifecycle management, not a CPU/memory/disk quota or permission sandbox.
The deployment owner must permit termination of owned worker descendants and
provide resource controls. A regression test starts a real child and verifies
that timeout cleanup terminates it; it does not weaken or skip the deadline test.

Native behavior references:
[Python subprocess](https://docs.python.org/3.11/library/subprocess.html) and
[Windows taskkill](https://learn.microsoft.com/windows-server/administration/windows-commands/taskkill).
