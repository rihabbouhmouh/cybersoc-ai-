# Student 3 progress and remaining acceptance work

> For the verified 7 December status, merged PRs, implemented canonical graph and
> remaining owner inputs, use [Student 3 completion status](Aya_independent_work_complete.md).
> The earlier checkpoints and outstanding-work wording below are historical.

Start with [current generated status](Aya_student3_current_status.md) and
[team handoff/review order](Aya_student3_handoff.md). Aya_student3_report.md remains
the historical authored-corpus report; its scores are not current official-source
or held-out results.

## Implemented

- Typed No-RAG/vector/graph/hybrid tools, filters, provenance and explicit errors.
- Qdrant ingestion, synthetic incident Neo4j graph and stable source/evidence IDs.
- Pinned embeddings/runtime, token-limit guards and operator ingestion checks.
- Source pinning, candidate inspection/quarantine and review scaffolding.
- Official ATT&CK chunks, lexical graph matching and malware USES knowledge.
- Opt-in malware graph/hybrid evidence and explicit-ID CVE/CWE graph retrieval.
- Official CWE/CVE snapshots with provider-attributed weakness assertions.
- Proposed incident graph-view helper/schema/example for Student 4.
- Development comparisons, negative cases, tool timings, grounding review
  scaffolding, local status/telemetry and module CI.

Official content remains review pending and features stay off by default. These
implementations do not establish independent quality or complete SOC integration.
Read-only code does not enforce database permissions; hashes do not grant source
approval. Actual model-answer support is still unmeasured.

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

## Acceptance checklist

| Deliverable | Implemented | Required to finish |
| --- | --- | --- |
| Retrieval services | Baseline and official previews | Review/merge contracts, integrate consumers, select approved configuration |
| Graph schema | Synthetic incidents and official source relationships | Real canonical entity ingestion, authorization and semantics review |
| Tool contracts | Models, schemas, examples, explicit failures | Students 2/4 freeze and exercise real workflow calls |
| RAG comparison | Recorded development results and diagnostics | Independent final cases, agreed configuration and actual answer-support assessment |

## Remaining priorities

The frozen-dataset evaluation runner is now implemented and can be exercised
with independently reviewed data once available. It validates data/source/config
bindings, distinguishes errors from misses, and leaves independence unverified.
See Aya_reviewed_evaluation_runner.md. Actual final cases/review and SLM-answer
support assessment are still required; implementation is not final study evidence.

The answer-capture harness now freezes evidence/prompts, checks actual model
token budgets, preserves failed outputs and prepares blank semantic-review
worksheets. See Aya_model_answer_evaluation.md. It has been tested with transport
fixtures, not genuine model answers. Planned independent preparation is complete;
Aya_independent_work_complete.md lists the specific team inputs needed next.

1. Review/merge the branch chain and consumer enum changes. Student 4 owns the
   proposed public graph route. Main receives nothing until maintainers merge.
2. Connect one authorized real incident using backend-owned IDs, agents and UI
   evidence/graph display. Synthetic IDs do not substitute for actual ingestion.
3. Obtain independently authored/adjudicated cases with Student 5, freeze the
   final split and evaluate actual SLM answers against retrieved evidence.
4. Evaluate an unanswerable-query policy. Vector/hybrid still return irrelevant
   context; the previous score-cutoff experiment failed validation and was not
   enabled. Do not tune on the final test set.
5. Finish real least privilege, secrets, incident access and resource controls
   with Students 1/4; verify model/monitoring/Wazuh operation.
6. Complete the integrated report and maximum-five-minute team demo, clearly
   separating historical, development, independent and end-to-end evidence.

Broader corpora, vulnerability-aware vector/hybrid indexing, reputation providers
and extra enrichment services are optional scope decisions, not all mandatory
before the academic prototype can be accepted. NVD specifically is not required
by the supplied brief. More imports do not replace integration and evaluation.
