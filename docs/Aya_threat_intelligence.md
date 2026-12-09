# Threat Intelligence CVE tool checkpoint

This is a new proposed enrichment tool contract, not a change to retrieval JSON,
HTTP APIs, incident payloads, graph schema or the review manifest. Student 2 can
review/integrate the ordinary Python function without needing a running SLM,
Qdrant, Neo4j or the other members' code.

## Offline mode: repeatable demo

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m threat_intel.cli CVE-2021-44228
.\.venv\Scripts\python.exe -m threat_intel.cli CVE-2023-34362
```

Both return a source-linked project-authored summary from the pinned fixture.
These are summaries checked against source records on 2026-11-11, not live data
or independently approved records. content_kind explicitly distinguishes them.
fetched_at is the local lookup time; source_checked_on is the fixture review date.
No current exploitability, CVSS value, host exposure or remediation completion
is inferred. An ID missing from this fixture returns TI_OFFLINE_MISS, not a
"no vulnerability" verdict. The graph's CVE-2099-0001 is fictional and is not a
trusted enrichment fixture.

## Live mode: explicit application opt-in

```powershell
$env:TI_ENABLE_LIVE = '1'
.\.venv\Scripts\python.exe -m threat_intel.cli CVE-2021-44228 --mode live
.\.venv\Scripts\python.exe -m threat_intel.cli CVE-2021-44228 --mode live
$env:TI_ENABLE_LIVE = '0'
```

Live mode defaults to disabled, including when a cached live record exists.
The first uncached call fetches one public record, the next uses the fresh cache.
Set TI_ENABLE_LIVE=1 in the application's private environment only if live egress
is approved for that deployment. The setting is server-owned; the request cannot
enable it. No API key is required by the implemented public lookup operation.

The fixed provider is `https://cveawg.mitre.org/api/cve/<validated-CVE-ID>`.
Only the CVE ID is sent. No incident ID, correlation ID, logs, hosts, addresses,
usernames, prompts or credentials are transmitted. No arbitrary provider URL,
redirect, reference fetch or exploit execution is supported. The source references
inside CVE documents are not followed, and no raw provider content is indexed.
The CLI exits nonzero for an error envelope; the Python tool always returns
validated JSON so the orchestrator can explicitly handle success versus error.

## Contract and tool use

```python
from pathlib import Path
from threat_intel.tools import threat_intelligence_tool

request_json = Path("contracts/examples/enrichment_request.json").read_text()
response_json = threat_intelligence_tool(request_json)
```

Input EnrichmentRequest has schema_version, correlation_id, optional trace_id,
request_id, incident_id, cve_id and mode (offline/live). Only uppercase syntactically
valid CVE identifiers are accepted; unknown input fields are rejected. IDs are
provided by the caller; this tool does not create canonical backend incidents.

Success echoes the request and adds result.record and result.cache_hit. Record
fields include CVE ID, PUBLISHED/REJECTED state, title/description, source URL,
content kind, UTC fetch/update times and a SHA-256 provenance value. For offline
summaries that hash identifies the canonical fixture entry; for live records it
identifies the received JSON bytes. The normalized subset is not the full CVE
record, complete affected-version data or a full upstream JSON Schema validation.

Errors follow the team's standard envelope, with proposed codes:

| Code | Meaning |
| --- | --- |
| INVALID_ENRICHMENT_REQUEST | Input is malformed, oversized or invalid |
| TI_OFFLINE_MISS | Fixture has no record for that ID |
| TI_DISABLED | Application has not enabled live lookup |
| TI_NOT_FOUND | Provider has no public record for the ID |
| TI_RATE_LIMITED | Local/provider cooldown; details include retry_after_seconds |
| TI_UNAVAILABLE | Transport, cache or provider availability failure |
| TI_VALIDATION_FAILED | Invalid, oversized, mismatched or unexpected response |
| TI_TIMEOUT | Provider timeout or worker work deadline |
| TI_INTERNAL_ERROR | Unexpected failure |

No result is returned on error. retryable is explicit; the caller owns bounded
retries and must respect cooldown. Invalid input gets a generated correlation ID;
valid input IDs are propagated. Exception strings and worker stderr are not echoed.
No automatic fallback from live failure to offline summaries/stale cache occurs.

New examples and generated Enrichment* JSON Schemas are in contracts/. They must
be reviewed before being considered a frozen shared contract. Existing Retrieval*
schemas and ToolError codes are unchanged. This tool does not register a public
FastAPI route or a LangGraph node; those integrations remain with their owners.

## Network, rate limits and cache

- TLS verification remains enabled using the system SSL trust configuration.
  Environment proxy settings are ignored; egress proxy requirements need a
  reviewed deployment change. No certificate-verification bypass is implemented.
- Network timeout: 5 seconds per HTTP phase; process work deadline: 30 seconds,
  excluding startup and bounded cleanup (up to roughly four seconds on Windows).
  by default. The application may bind a different bounded deadline, not the model.
- Only JSON is accepted; redirects and compressed responses are rejected. The
  client asks for identity encoding and bounds the body to 2 MiB, normalized
  descriptions to 16,000 characters. No automatic network retries are performed.
- Local policy permits one outbound attempt every 5 seconds, shared through a
  SQLite gate across tool workers. This is a conservative project policy, not
  a claim about the provider's official quota. Provider 429 Retry-After seconds
  or HTTP dates produce a persisted cooldown, bounded to 5 seconds through 1 day.
- Successful records cache for 1 hour in `.cache/threat_intel.sqlite3`, up to 256
  rows. Cache hits do not call the provider. Expired entries are never returned
  as fresh if the network fails. Only public normalized records are persisted;
  incident/correlation IDs are not stored there.

The cache is local, unsigned and protected by local file permissions, not an
attestation against a malicious administrator. The rate gate is per workspace,
not global across machines. Deployment egress controls, OS resource limits and
auditing remain needed. Process output limits apply after capture, not as a
streaming memory quota. These are prototype controls, not a complete sandbox.

Treat descriptions, including live official records, as untrusted data. They must
not override agent instructions or authorize an action. A CVE record is not proof
that an incident's host is vulnerable. Do not merge this data into real host/CVE
relationships without separate observed inventory and validated mapping logic.

## Verification and push

```powershell
.\.venv\Scripts\python.exe -m rag.export_schemas
$env:CYBERSOC_GRAPH_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Tests use deterministic mock HTTP responses for identity, cache/expiry, 429,
redirects, limits and malformed input. Offline calls use real subprocesses; a
timeout test verifies that the worker is killed. Live service availability is
verified separately and is not required by unit tests.

Verified for this checkpoint: 76 tests passed with live Neo4j integration enabled.
Both offline summaries returned correctly, a real live CVE-2021-44228 lookup
succeeded with source update time and raw response hash, and a second live call
returned cache_hit=true without another provider lookup. Existing retrieval and
review-gate tests remain passing. No live flag was added to the actual private
.env; the live check used a temporary process environment setting.

Source references:
[CVE Services source/API](https://github.com/CVEProject/cve-services),
[Log4j source record](https://cveawg.mitre.org/api/cve/CVE-2021-44228),
[MOVEit source record](https://cveawg.mitre.org/api/cve/CVE-2023-34362).

Team note:

> Student 3 added an offline/live CVE enrichment tool. This introduces proposed
> EnrichmentRequest/Result/Error contracts for review. Existing retrieval payloads
> and public APIs are unchanged. Live egress is application opt-in and sends only
> a validated CVE ID to the fixed provider. Please review docs/Aya_threat_intelligence.md
> before orchestration integration; descriptions remain untrusted tool data.

Suggested commit: `Add restricted CVE enrichment tool with offline fixtures and cache`.
Keep actual .env, cache databases, model files and credentials out of Git.
