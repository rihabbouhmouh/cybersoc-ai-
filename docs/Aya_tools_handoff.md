# Student 3 retrieval tools: proposed integration handoff

These are independently testable Python tools for Student 2 to review and wrap in LangGraph;
they do not implement or assume the team's future agent state/API/authentication.

The existing RetrievalRequest/Result models, HTTP endpoints and graph schema are
unchanged. Tool errors use the architecture agreement's standard error shape,
with proposed retrieval-specific codes. New schema files describe the tool union;
these additions require team review before freezing the integration contract.

## Interfaces

```python
from pathlib import Path
from rag.tools import rag_tool, knowledge_graph_tool

# Works without Docker, embeddings or a model endpoint: fixture mode is no_rag.
request_json = Path("contracts/examples/retrieval_tool_request.json").read_text()
response_json = rag_tool(request_json)
print(response_json)
```

- `rag_tool(request_json)` accepts modes no_rag, vector, hybrid.
- `knowledge_graph_tool(request_json)` accepts graph mode only.
- `call_tool` is the common application adapter; expose the role-specific
  functions to the orchestrator, not ingest/connect/raw query methods.
- Input is existing RetrievalRequest JSON, not free-form tool arguments or Cypher.
- Output is existing RetrievalResult JSON on success, or ToolError JSON on failure.
- Worker stdout is parsed and validated against the union; request identity and
  evidence count are checked before returning it.
- A successful empty evidence list is not an outage. On error there is an `error`
  object and no `result`; the orchestrator must branch on that distinction.

Defaults: 30-second processing deadline (plus startup/bounded cleanup), a
20,000-character JSON input limit and 1,000,000-byte worker stdout limit. The input schema also limits query
length, IDs and top_k. Deadline/mode allowlist are server-owned configuration,
not model-selected arguments. Bind them in the application wrapper when creating
the LangGraph tool; do not let the model call Python implementation kwargs.

## Error handling

| Code | Retryable | Meaning |
| --- | --- | --- |
| INVALID_RETRIEVAL_REQUEST | no | Malformed, oversized or schema-invalid JSON |
| INVALID_TOOL_MODE | no | Mode is not accepted by this role |
| RETRIEVAL_TIMEOUT | yes | Worker processing deadline elapsed |
| RETRIEVAL_UNAVAILABLE | yes | Worker startup or dependency connection failure |
| RETRIEVAL_VALIDATION_FAILED | no | Invalid, conflicting or mismatched evidence/output |
| RETRIEVAL_CONFIGURATION_ERROR | no | Authentication, missing model/library/index or backend readiness requires attention |
| RETRIEVAL_INTERNAL_ERROR | no | Unexpected worker/backend failure |

Retryable means the caller may use its own bounded read retry policy; the tools
do not retry automatically. Raw exception strings, stderr, queries and credentials
are not copied into errors. Invalid requests get a generated correlation_id because
their input identity could not be validated. Valid requests preserve correlation,
trace, request and incident IDs in errors. The generated error schema and example
are in contracts/jsonschema and contracts/examples.

## Deadline and permissions

Every call launches only the fixed local command `python -m rag.tool_worker`,
using the current virtual environment and repository root. JSON goes through stdin;
there is no shell interpolation. `subprocess.run` kills and waits for the worker
on timeout. This prevents abandoned local retrieval threads; server-side requests
are still governed by each database's query timeout. The worker only calls
retrieve(), not schema creation/ingestion or response actions. It is not an OS
sandbox or database permission system. Existing graph read-only deployment/RBAC
limitations still apply; backend must authorize the incident before invoking it.

The 1 MB stdout check occurs after capture, not as a streaming memory quota.
Stderr is captured and discarded. Production resource quotas, bounded diagnostic
logging, secret redaction and audit retention need a reviewed deployment design.
Creating a process per call adds startup/model-load overhead: this is an isolation
baseline, not high-throughput serving. Direct retrieval remains available for
experiments; do not compare tool latency with previous direct-call latency.

The worker may need to download its model if missing. Pre-download/ingest models
before starting a workflow; set HF_HUB_OFFLINE=1 after the model is cached for
reproducible demo calls. Timeout can interrupt a download and leave an incomplete
cache file that the model library can resume later.

## Integrating safely with the future orchestrator

1. Backend authorizes incident access and provides canonical IDs.
2. Student 2 creates a RetrievalRequest and maps investigation mode names explicitly
   to no_rag/vector/graph/hybrid; hybrid_rag is not a retrieval mode.
3. Call the matching tool and validate output as RetrievalResult | ToolError.
4. On success, add evidence IDs and excerpts to the state as untrusted data.
   Evidence is not an instruction, a verified incident classification or approval.
5. On failure, mark the enrichment step failed/retryable and use the orchestrator's
   deterministic fallback. Never interpret a timeout as "no threat found".
6. Audit request/correlation IDs, tool role, evidence IDs, status and duration with
   Student 1's telemetry design. No full-prompt or private-query logging is enabled.

## Tests and push message

```powershell
.\.venv\Scripts\python.exe -m rag.export_schemas
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Tests include a real No-RAG child process, a real killed-on-timeout process,
role restriction, sanitization, validation and wrong-incident output rejection.
The full suite passed 44 tests with live Neo4j integration enabled. Live tool
calls also returned empty No-RAG evidence, T1021/T1110 for demo-inc-ssh, and T1110
first for the password-guessing hybrid query.

Suggested commit: `Add retrieval tool adapters and sanitized error contracts`.
Share this note with the team; no message is sent automatically:

> Student 3 added proposed RAG/KG tool wrappers and retrieval-specific error codes
> using the agreement's standard error envelope. Existing retrieval success JSON
> and HTTP APIs are unchanged. Please review docs/Aya_tools_handoff.md and the new
> tool JSON Schemas before orchestration integration. Calls enforce a process
> deadline, propagate IDs and return explicit errors rather than silent fallback.
