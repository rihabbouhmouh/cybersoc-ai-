# Student 3 progress and remaining work

## Working baselines

- Python virtual environment and isolated requirements; private .env ignored.
- Local Qdrant and Neo4j services with separate development data.
- No-RAG, Vector-RAG, Graph-RAG and Hybrid-RAG behind one typed interface.
- Nine MITRE-linked authored summaries, synthetic incident graph and stable IDs.
- Schema/source checks, content hashes, bounded top_k and database timeouts.
- Rank fusion without averaging incompatible scores; explicit dependency failures.
- Twelve development queries and saved mode comparisons. Hybrid development
  Recall@3/MRR@3 are 1.0; this is not a held-out quality claim.
- Proposed read-only tool wrappers with validated JSON, sanitized errors and
  process deadlines; details in Aya_tools_handoff.md.
- A pinned development manifest blocks unreviewed document/fixture changes before
  ingestion. Runtime checks detect stale index metadata and altered source records;
  details in Aya_ingestion_review.md. Independent approval and full poisoning
  protection remain pending.
- Proposed CVE enrichment tool with offline fixtures and an opt-in fixed live
  provider, cache/cooldown controls and provenance; see Aya_threat_intelligence.md.
- Proposed optional source filters and opt-in provenance for all retrieval modes;
  legacy calls keep their original JSON shape. Team review is pending; see
  Aya_filter_provenance_contract.md.
- Negative/adversarial retrieval challenge runner and citation/quote diagnostics,
  plus a reviewer support-assessment workflow. Actual model semantic faithfulness
  and independent held-out review remain unmeasured; see Aya_robustness_grounding.md.
- Existing embedding revision/artifact hashes and CPU runtime versions are pinned;
  runtime loading is verified/offline with explicit operator downloads. See
  Aya_embedding_lock.md. Independent model approval and full environment locking
  remain pending.
- Opt-in, local privacy-conscious tool timing/outcome hooks and read-only module
  status checks; see Aya_tool_operations.md. Platform monitoring/immutable audit
  storage is not deployed by this module.
- Read-only demo runner and generated Markdown baseline report tied to recorded
  artifacts; see Aya_integration_demo.md and Aya_student3_report.md. They explicitly
  separate Student 3's baseline from the incomplete end-to-end team platform.
- An offline vector-score abstention calibration/validation experiment with split-
  leakage guards. No runtime cutoff is installed; independent review and broader
  testing remain pending. See Aya_abstention_study.md.
- Offline candidate inspection/private staging with metadata-only defaults,
  optional public-content retention, heuristic flags and unapproved review packets.
  No automated promotion; see Aya_candidate_intake.md.

## Remaining Student 3 acceptance work

Explicit CVE/CWE lookup is now available behind a disabled-by-default official
graph preview flag, with source records and provider-attributed relationship
evidence. Provenance enums are expanded for review. This does not enable
vulnerability-aware vector/hybrid retrieval or real host findings; see
Aya_vulnerability_graph_retrieval.md.

A proposed IncidentGraphResult model and read-only incident view adapter now
support Student 4's graph route proposal. This is a separate visualization
payload, not a change to RAG evidence. Current data is synthetic; HTTP auth,
canonical incident existence and real incident ingestion remain with integration.
See Aya_incident_graph_view.md before adopting the contract.

Two complete official CVE records now have provider-attributed structured CWE
assertions. A separate graph contains nine nodes/seven edges, including three
in-subset CVE/CWE links; one out-of-subset assertion is retained without inventing
a weakness node. Runtime integration remains pending. See Aya_official_cve_cwe_links.md.

A bounded official CWE API snapshot now contains six weakness records with full
source data/terms and an isolated seven-node/four-edge CHILD_OF staging graph.
Runtime CWE retrieval and source-supported CVE mappings remain pending. Source
statuses and observed API version are preserved; see Aya_official_cwe_import.md.

The shared embedding wrapper now rejects over-limit queries/document batches
before inference, preventing silent 512-token truncation while preserving the
existing request contract and sanitized error code. See Aya_embedding_token_limits.md.
Downstream SLM prompt/context budgeting remains a separate integration task.

The official preview can now opt into malware-name/ID/alias matching and verified
USES traversal. It returns source-backed relationship evidence plus technique
context, with a reserved association slot in hybrid results. This expands the
optional provenance content-kind enum; defaults stay unchanged. See
Aya_malware_aware_retrieval.md for team review and source-filter semantics.

Official malware source associations now exist in a separate staging namespace:
20 malware records and 20 genuine USES relationships to selected techniques,
with full source records/license, pin checks and operator-only neighbor queries.
This does not enable malware-aware runtime retrieval or imply real host findings;
see Aya_official_malware_graph.md. Shared HTTP/JSON interfaces remain unchanged.

Official preview graph matching now uses BM25 anchors from pinned source content
and source-diverse chunk selection, without adding development-query synonyms.
This is lexical graph entry/traversal, not semantic reasoning or real incident
integration. Unanswerable behavior is explicitly checked; see Aya_official_graph_matching.md.

An opt-in official ATT&CK retrieval preview now routes vector/graph/hybrid calls
to the separate official stores. Development remains default. Its expanded
provenance enums and optional pending-review date require consumer/team review;
see Aya_official_retrieval_preview.md. Official graph lookup currently uses only
explicit technique IDs/names and has no real incident association.

An official ATT&CK STIX extraction path now prepares pinned source records and
their license for review. Runtime still uses the authored development corpus;
official-content graph indexing, runtime adoption and re-evaluation remain pending. See
Aya_official_attack_import.md. This does not import NVD/CWE or real SOC alerts.
Lossless deterministic official-content chunking is now implemented: 23 staged
chunks cover all nine technique descriptions with stable IDs and source hashes.
Tokenizer-aware preflight now passes for all 23 chunks (maximum 233/512 tokens),
and a separate official Qdrant staging index contains 23 verified points.
Neo4j official-content staging now has 33 verified nodes and 23 HAS_CHUNK edges
in a separate namespace. Shared provenance support, runtime adoption and
re-evaluation remain pending. Do not select the staging collection in the old
runtime configuration.

Student 1's infrastructure merge was reviewed: optional Qdrant API-key support,
observability mounts/docs and a Wazuh URL value were corrected. Actual isolated
Qdrant 1.15.5/client 1.12.2 ingestion/retrieval passed; full model/monitoring/Wazuh
deployment remains unverified. See Aya_student1_integration_review.md.

Repeated JSON tool-boundary timing is now available, with first-call separation,
explicit failure accounting and successful/all-outcome percentiles. It complements
direct-service timings, without claiming concurrency or LLM performance. See Aya_tool_latency.md.
Four-mode recorded timing comparison now validates sample accounting and rejects
mixed metadata or stale percentile summaries; these remain local smoke results.

The module now includes a Windows/Linux GitHub Actions workflow for offline
tests and exported-schema drift checks. Its first hosted run must be verified
after pushing; Student 1 should review it for the team pipeline. See Aya_ci_checks.md.

1. Team review/freeze of request/result split, graph schema, tool error codes and
   mode mapping. Student 2 must integrate tools; Student 4 owns public HTTP APIs.
2. Review/adopt the new optional filter/provenance contracts and integrate consumer
   models. Current metadata reports development review status, not independently
   validated quality/confidence. Broader source types and access policies remain.
3. Operationalize candidate review/quarantine and obtain independent sign-off.
   Local inspection/staging now exists; retention/access policies and promotion
   still require reviewed procedures. No CLI grants approval automatically.
   The baseline now has model artifact pins, corpus consistency checks and
   malicious-document tests; complete transitive/runtime/deployment locking is
   still pending. Hashes/URL validation alone do not prevent all poisoning.
4. Expand and evaluate the CVE enrichment baseline as needed. IP/domain reputation,
   inventory-to-CVE matching and operational threat-intelligence quality testing
   are not implemented. Review the new enrichment contracts before integration.
5. Expanded, independently labeled held-out data; negative/unanswerable cases;
   evidence faithfulness and robustness evaluation. No-RAG retrieval recall does
   not measure the LLM's ability to answer without evidence.
   Negative development cases now exist and show nonempty irrelevant context for
   vector/hybrid. A separate development calibration/validation study now exists,
   but no runtime rejection policy is enabled and independent model-answer support
   review remains pending. Challenge cases were not reused as final test data.
   Offline candidate-data checks now detect normalized overlap with all existing
   development sets, flag token-similar queries and create an unapproved review
   worksheet tied to input/manifest hashes. See Aya_evaluation_data_review.md.
   This tooling supplies no independent labels or final-test approval.
6. Deployment-level least privilege, resource limits and authorization with
   Students 1/4; audit/metrics and end-to-end incident integration with Student 2.
7. Extend the baseline report/runbook/demo with independently reviewed final
   experiments and actual team integration. A repeatable Student 3 demo and
   generated baseline report now exist; the final team report/video remain pending.

Team integration is pending. Missing services must not be reported as implemented.
Current examples allow integration testing independently, without taking ownership
of other modules. The tool checkpoint passed 44 tests with live Neo4j integration.
