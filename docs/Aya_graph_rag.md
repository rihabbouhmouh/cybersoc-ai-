# Neo4j schema and Graph-RAG checkpoint

This is a proposed Student 3 graph schema for team review. HTTP endpoints and
RetrievalRequest/RetrievalResult JSON are unchanged. `mode="graph"` now works;
`hybrid` is documented separately in [Hybrid-RAG setup](Aya_hybrid_rag.md). Graph retrieval returns evidence, not generated
answers, incident classifications, approvals or executable actions.

## Start and test from the repository root

Docker Desktop must be running. Dependencies are already in requirements-rag.txt.
The existing private `.env` supplies Neo4j credentials; do not print or commit it.

```powershell
docker compose -f compose.rag.yml up -d
.\.venv\Scripts\python.exe -m rag.cli graph-init
.\.venv\Scripts\python.exe -m rag.cli graph-status
.\.venv\Scripts\python.exe -m rag.cli query "Investigate this incident" --mode graph --incident-id demo-inc-ssh
.\.venv\Scripts\python.exe -m rag.cli query "T1486" --mode graph
.\.venv\Scripts\python.exe -m rag.cli query "password guessing" --mode graph
.\.venv\Scripts\python.exe -m rag.cli evaluate --mode graph --output evaluation/results/graph_development.json
```

`graph-init` applies named uniqueness constraints, then upserts all fixture data
and an initialization marker in one explicit data transaction. Running it twice
does not add duplicates. No nodes, edges or constraints are dropped. Upsert does
not remove stale relationships if fixtures are later changed; use a reviewed
migration/new namespace for a different corpus. A failed data transaction rolls
back; successfully created schema constraints may remain and are safe to retry.

Unit and opt-in integration tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
$env:CYBERSOC_GRAPH_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Integration tests upsert synthetic data into `student3_graph_test_v1` and leave
that isolated namespace for inspection. Runtime demo data uses
`student3_graph_demo_v1`. These are logical namespaces in the same local database,
not an authorization mechanism. The existing vector collection is untouched.

## Proposed graph model

Verified on the local Neo4j service: 26 tests passed, including repeat-ingestion,
incident traversal, explicit technique lookup and unmatched-query checks. The
demo namespace contains 53 nodes (9 techniques, 34 terms, 2 each of alert/host/
user/IP, 1 fictional CVE and 1 metadata node) and 44 relationships.

Development evaluation on the existing 12 cases, k=3:

| Metric | Graph result |
| --- | --- |
| Recall@3 | 1.0000 |
| MRR@3 | 0.9583 |
| Warm-query latency p50 | 12.29 ms |
| Warm-query latency p95 | 22.33 ms |

Case dev-01 returned T1021 before T1110 because both matched reviewed terms and
ties sort by technique ID. No terms/labels were changed to improve these results.
These are one-pass development timings; comparison with earlier vector timings
is not a controlled performance experiment. Curated graph terms overlap this
small corpus and known development vocabulary. Broader held-out testing is needed.
Raw outputs are in `evaluation/results/graph_development.json`.

To inspect incident relationships visually in Neo4j Browser at localhost:7474:

```cypher
MATCH p=(ip:IP {namespace: 'student3_graph_demo_v1'})
  -[:SOURCE_OF]->(a:Alert)-[:INDICATES]->(t:Technique)
RETURN p LIMIT 50;
```

### Push checkpoint

Stage the current code, schema, synthetic fixture, documentation, tests and graph
evaluation report. `.env.example` is a template and belongs in Git; `.env` and
all actual credentials remain private. Nothing was committed or pushed by this
implementation. Suggested commit message:

```text
Add proposed Neo4j schema and Graph-RAG retrieval baseline
```

All nodes have `namespace` and `id`. Each label has a composite uniqueness
constraint on those properties. Schema source: `knowledge_graph/schema.cypher`.

| Label | ID convention | Meaning |
| --- | --- | --- |
| IP | canonical address | Synthetic source address from documentation range |
| Host | backend host ID; demo-host-* in fixtures | Target system |
| User | backend user ID; demo-user-* in fixtures | Account involved |
| Alert | backend alert ID; demo-alert-* in fixtures | Observation with incident_id |
| CVE | CVE identifier | Vulnerability reference, requires a vetted source in real data |
| Technique | MITRE Txxxx | Source-linked project-authored technique summary |
| Term | normalized reviewed phrase | Lookup anchor linked to a Technique |
| RetrievalMeta | schema | Schema version and fixture/corpus hashes |

```mermaid
graph LR
  IP -->|SOURCE_OF| Alert
  Alert -->|TARGETS| Host
  Alert -->|INVOLVES| User
  Host -->|HAS_VULNERABILITY| CVE
  Alert -->|INDICATES| Technique
  Term -->|REFERS_TO| Technique
```

`INDICATES` means a synthetic, asserted association in this demo; it does not
prove a real attack. Backend remains the owner of canonical incident/alert IDs.
No incident records are created in backend storage.

`datasets/graph_seed.json` contains two fictional incidents. The address range
203.0.113.0/24 is used only for documentation. `CVE-2099-0001` is explicitly a
fictional fixture, not a real CVE claim. No enrichment fetches this identifier.
Technique summaries reuse the nine reviewed public-source development documents;
no private logs, user identities or external graph queries are ingested.

## Retrieval behavior and scores

1. Extract explicit parent technique IDs from query text, e.g. T1110.
2. Match whole reviewed terms/phrases, then follow Term -> Technique edges.
3. Traverse Alert -> Technique edges for the request's incident_id in the demo
   namespace. This can return evidence even when query text has no known anchors.
4. Deduplicate techniques and sort by highest match score, then technique ID;
   limit to top_k and validate evidence content hashes and the existing schema.

Scores are deterministic priorities: explicit ID 1.0, incident link 0.9, reviewed
term 0.8. They are not probabilities and are not directly comparable with vector
cosine scores. An initialized graph with no matching anchors/incident returns
empty evidence; an uninitialized graph or dependency failure raises an error.
No semantic free-text understanding or arbitrary multi-hop reasoning is claimed.
Terms are curated with the corpus and must not be tuned against a final test set.

## Permissions and boundaries

All runtime queries are fixed templates with parameterized values and limits.
Query text is never passed to Neo4j as executable Cypher. No APOC, LOAD CSV, shell
commands, arbitrary query tool, or external enrichment is exposed. Database
access is server-configured. Per-query/connection timeouts are bounded; the full
multi-query call is not yet controlled by a single cancellable workflow deadline.

Optional NEO4J_READ_USER/NEO4J_READ_PASSWORD configure runtime credentials;
NEO4J_WRITE_USER/NEO4J_WRITE_PASSWORD configure ingestion credentials. Blank values
fall back to the current local-development account. Neo4j READ_ACCESS routing is
not a substitute for database permissions: this local Community-edition demo
uses the existing admin account. Student 1 must provide actual least-privilege
read-only enforcement or a restricted retrieval service before deployment.
Do not expose ingestion/admin tools to agents. Backend authorization must verify
incident access before calling retrieval; namespaces alone do not isolate users.

The fixture/hash checks are validation and accidental-change detection, not a
guarantee against a malicious administrator who can edit data and hashes. Retrieved
text remains untrusted data. No production ingestion or real CVE mapping is added.

## Team notification before adopting the schema

> Student 3 Graph-RAG checkpoint is ready for review. Public APIs and retrieval
> JSON are unchanged. Please review knowledge_graph/schema.cypher and the node/
> relationship meanings in docs/Aya_graph_rag.md before building against them.
> Demo fixtures and test namespaces are synthetic and separate from backend
> incident persistence. Student 2: graph mode now returns evidence through fixed
> templates and propagates dependency failures. Student 1: review runtime read-only
> enforcement before deployment. Student 5: graph evaluation uses curated lookup
> terms and development labels; the final test set must be independent.

References: [Neo4j constraints](https://neo4j.com/docs/cypher-manual/5/constraints/create-constraints/),
[Python driver transactions](https://neo4j.com/docs/python-manual/current/transactions/).
