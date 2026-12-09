# Proposed incident graph view adapter for Student 4

Branch `feature/aya-incident-graph-adapter` follows
`feature/aya-official-cve-cwe-links`. This implements Student 3's read-only side
of the proposed `GET /api/v1/incidents/{id}/graph` interface. **No HTTP route is
added here.** Student 4 owns route/authentication/incident lookup and needs to
review the payload before treating it as frozen.

## Contract and handoff

`knowledge_graph/view_contracts.py` defines IncidentGraphResult with the proposed
schema_version/correlation_id/incident_id/result envelope and optional trace_id.
`result` contains nodes, directed edges and truncated. Node/edge IDs are stable
strings; edges always reference returned nodes. Public types map entities to
IP/Host/User/Alert/Technique/CVE (CWE/Malware are reserved in the proposed model).
The current incident adapter does not return unconnected staging knowledge.

Node `data` is explicitly typed: entity_id, synthetic, source_ref/source_url and
the fictional CVE's explanatory note. Optional empty fields are omitted. Arbitrary
database properties, credentials, node text bodies and Neo4j internal numeric IDs
are not exported. Technique links must match their MITRE identity. The frontend
should render labels as text and display a clear synthetic-data indicator.

Schema: `contracts/jsonschema/IncidentGraphResult.json`.
Example: `contracts/examples/incident_graph_result.json`.
Existing retrieval/enrichment schemas are unchanged. This visualization contract
is separate from RetrievalResult: a graph picture and RAG evidence have different
purposes.

Backend callable:

```python
from knowledge_graph.incident_view import get_incident_graph

# First: authenticate, load the canonical incident, authorize access.
graph = get_incident_graph(
    incident_id=incident.id,
    correlation_id=correlation_id,
    trace_id=trace_id,
)
# Return through Student 4's reviewed response model/error handling.
```

The helper is synchronous and closes its Neo4j driver even on failure. From an
async FastAPI handler, run it in the framework's threadpool instead of blocking
the event loop. Applications with managed drivers can call
`read_incident_graph(store, ...)` directly and own the lifecycle. No browser or
model supplies Cypher, namespace, database credentials or limit configuration.

## Scope, truncation and errors

The adapter currently supports the reviewed synthetic incident namespaces
`student3_graph_demo_v1` and `student3_graph_test_v1`. It is not production incident
ingestion. Student 4 can exercise the demo fixtures now; canonical real incident
IDs require the separately agreed ingestion/mapping work before this helper can
serve their graphs.

It starts from matching Alert nodes, returns incident-linked source IPs, hosts,
users and techniques, and follows host vulnerability edges for a second hop.
Shared entities may belong to several incidents, but unrelated alerts are not
traversed. Parameterized queries restrict every node to the selected namespace.
Internal Term, RetrievalMeta and official chunk nodes are omitted.

Default limits are 100 nodes/200 edges, with hard ceilings 500/1000. Fixed-scope
database reads fetch a bounded extra row to detect truncation and use existing
query timeouts. Selection keeps alert roots first and direct links before second
hops. Edges requiring omitted endpoints are dropped; truncated becomes true.
Deduplication uses stable typed entity IDs and endpoint/type-derived edge IDs.
The flag can conservatively indicate a limit even when duplicate rows consumed
query capacity. Limits do not remove the need for backend authorization or real
resource limits.

An initialized graph with no matching alerts returns empty arrays. It cannot
decide whether a canonical backend incident exists. Student 4 performs that check
and returns 404 for a missing incident. Connection failures, stale metadata or
invalid graph contents raise errors; the route should return a sanitized graph
unavailable response (typically 503), never a successful empty graph. Invalid
caller input is validated before database calls and should use the team's normal
validation response. Do not echo exception strings to API clients.

## Local check

```powershell
python -m knowledge_graph.incident_view demo-inc-ssh
$env:CYBERSOC_GRAPH_INTEGRATION = '1'
python -m pytest -q tests/test_incident_view.py
```

Docker/Neo4j must be ready and the existing demo graph initialized. Reads perform
no ingestion or writes. Read routing does not establish least-privilege database
permissions; the local development account may still be administrative.

Student 4: review the new model/example, preserve the shared correlation envelope,
and call the adapter only after incident authorization/existence checks. The
proposed route has not been implemented or tested as an HTTP endpoint here.

Validation: **288 tests passed**, including live graph/cached embedding checks.
The live SSH example has seven nodes and six edges, excludes the phishing
incident, preserves stable IDs across repeated reads and marks the fictional
CVE as synthetic. Unknown graph IDs return empty arrays and bounded views
contain no dangling edges. The private-property fixture is not exported, driver
cleanup is tested on failure, and existing retrieval/enrichment schemas remain
unchanged. The new visualization schema/example require team review.
