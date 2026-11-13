# Student 3 demo and team integration runbook

## Prepare once, independently

Use Python 3.11 and the Student 3 requirements. Follow the setup/model-lock guides,
set private local database credentials in .env and start Docker Desktop. For a
fresh environment only:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-vector.txt
.\.venv\Scripts\python.exe -m rag.model_lock download
docker compose -f compose.rag.yml up -d
.\.venv\Scripts\python.exe -m rag.cli ingest
.\.venv\Scripts\python.exe -m rag.cli graph-init
```

This writes only the documented demo indexes. Never reset/delete existing team
data to prepare a demo. Review any manifest/namespace mismatch instead of bypassing
the checks. Actual model downloads may require normal TLS/network configuration.
No public endpoint, private incident data or another member's code is required.

## Repeatable read-only demonstration

```powershell
.\.venv\Scripts\python.exe -m rag.status
.\.venv\Scripts\python.exe -m rag.demo --output .cache/student3_demo.json
```

Expected five completed steps: no_rag returns no context, vector retrieves reviewed
MITRE evidence, graph follows reviewed terms/synthetic incident links, hybrid fuses
both rank lists, and CVE offline returns an explicitly authored summary. The CVE
lookup is separate enrichment, not proof the SSH incident involves Log4j. All
requests share a generated correlation ID and use different request IDs.

The runner does not start services, ingest, contact the live CVE provider, invoke
an SLM, change incidents, approve or execute actions. It calls the real validated
subprocess tools and saves their success/error payloads when --output is supplied.
An error makes the demo incomplete/nonzero; independent remaining checks continue
so an outage cannot be disguised as a successful full flow. Read-only does not
mean authorization is unnecessary for future real incidents: backend owns that.

The committed evaluation/results/student3_demo.json is a public development
snapshot. Do not overwrite it with private SOC data or pretend it is an integrated
agent investigation. The local .cache output is useful for rehearsals and ignored
by Git. A full demo may take around a minute on this development setup; rehearse
and use observed timing rather than guaranteeing a strict duration.

## Suggested Student 3 segment (about 2 minutes)

1. Explain scope: retrieval/enrichment tools, not detection or action execution.
2. Show the demo's four context outputs and source IDs; No-RAG is the baseline.
3. Open the filtered provenance example to show source URL, hashes/review status;
   explain that rank score is not truth probability.
4. Show the separate offline CVE summary and its content_kind/provenance.
5. Show the report: positive development comparison, negative-query weakness and
   why quotation checks do not establish model faithfulness.

Optional Neo4j view: use the namespace-scoped Browser query in Aya_graph_rag.md.
Optional safety demonstration: run tests/test_manifest.py; do not modify the active
corpus to stage an attack. The final team video must still fit the 5-minute project
limit and show other members' real components only when implemented. This segment
is not a substitute for the complete team demo or final experimental report.

## Rebuild the Markdown report

```powershell
.\.venv\Scripts\python.exe -m evaluation.report
```

This compiles recorded artifacts into Aya_student3_report.md. It does not rerun
benchmarks. It checks that the four positive reports share query/corpus hashes,
k and case IDs, that aggregate summaries match, and that referenced robustness/
model-check artifacts match the current review/model locks. Historical latency
and development-only labels are explicitly distinguished from current serving.

## Integration contracts to review

Checkpoint verification: 130 tests passed with live Neo4j/cached-model integration.
The real five-step demo completed with one correlation ID, distinct request IDs
and an observed total of 29.47 seconds inside its tool calls (not a latency SLO).
The refreshed local status passed all seven checks. Report compilation and
inconsistent-artifact rejection tests passed. The existing API/tool schemas and
retrieval behavior are unchanged.

| Owner from the supplied agreement | Required handoff |
| --- | --- |
| Student 1 | Private config/secrets, model cache/index provisioning, least-privilege runtime, process limits and telemetry sinks/retention |
| Student 2 | Call rag_tool/knowledge_graph_tool/threat_intelligence_tool; handle error envelopes and workflow fallback; propagate IDs; keep evidence untrusted |
| Student 3 | Maintain source/index/model versions, schemas/examples/tests, safe retrieval/enrichment and measured comparison artifacts |
| Student 4 | Authenticate/authorize incident access, supply canonical IDs, expose reviewed HTTP/OpenAPI/types and store results/audit references |
| Student 5 | Independently review model/data/labels, freeze held-out data and run actual generated-answer/faithfulness experiments |

The old root README member-role list predates that agreement; this handoff follows
the user's Student 3 scope without silently changing other members' implementations.

Request modes are exactly no_rag/vector/graph/hybrid. Investigation mode strings
such as hybrid_rag belong to a different boundary; agree explicit mappings rather
than accepting undocumented aliases. IDs remain backend-owned. Schema paths and
valid examples are in contracts/. Tool modules are ordinary Python functions, not
a separately deployed public service or an implemented LangGraph workflow.

Review the optional filters/include_provenance addition and the proposed enrichment
and error contracts before freezing consumer types. Legacy retrieval calls keep
their old response shape. A client opting into new metadata must update its models.
No LangGraph state schema, HTTP routes or approvals are invented by this runbook.

## Failure handling and rollback

1. If status fails, identify the component; inspect that component's local verify
   command. Never log .env/credentials or full private input to diagnose it.
2. Missing model: explicitly download the pinned revision. Hash mismatch: investigate
   or redownload that exact revision; do not auto-approve a changed hash.
3. Stale indexes: follow their documented refresh/migration rules. Changing/shrinking
   a corpus or model may need new collections/namespaces; upsert alone is not deletion.
4. Tool timeout/unavailable: record failure and use the orchestrator's bounded retry/
   fallback policy. Empty evidence and unavailable dependencies are different states.
5. Coordinate rollback of code, runtime, model/index versions and consumer schemas.
   Keep prior data/volumes available; do not force-push or reset shared data.

Pending: independent contract sign-off; real alert/incident integration; calibrated
out-of-domain rejection; independent semantic evaluation; full deployment security,
monitoring and immutable audit storage. A passing local demo does not close these.

Suggested commit: `Add repeatable Student 3 demo and baseline integration report`.
