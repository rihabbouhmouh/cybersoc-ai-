# Student 3: independent preparation and team acceptance

Updated 7 December 2026. The independent Student 3 implementation is ready for
team acceptance. The remaining work is shared integration and final evaluation;
additional providers or a new classification model are not needed to finish this
retrieval scope. This is not acceptance of the complete SOC platform or the final
experimental study. The deadline remains 1 January 2027.

Student 3 PR #8 and Student 4's provenance synchronization PR #7 were merged into
`integration/rihab-student2-cybersoc-ai`, now at `b649f83`. The saved OpenAPI schema
matches the generated schema on that branch. Earlier documents describing this
drift are historical. Student 2's Qwen PR #12 remains separate and open at the
time of this check; its shared metadata/review decision is still pending.

## Ready for handoff

- Four retrieval modes with typed tools, filters, provenance, safe failures and deadlines.
- Qdrant ingestion, Neo4j schemas and synthetic incident graph examples.
- Pinned ATT&CK/CWE/CVE imports and opt-in source/relationship retrieval previews.
- CVE enrichment, ingestion inspection/review controls and pinned embedding guards.
- Canonical incident ingestion with backend IDs, explicit server authorization,
  idempotent/concurrent writes and a bounded graph view for Student 4's route.
- Development comparisons, negative cases, source checks, operational smoke and CI scaffolding.
- Frozen reviewed-dataset runner plus real-model answer capture and claim-review tooling.
- Current report, integration notes and a synthetic Student 3 demo.

| Acceptance deliverable | Main implementation | Current boundary |
| --- | --- | --- |
| Stable retrieval services | `rag/contracts.py`, `rag/service.py`, `rag/vector.py`, `rag/hybrid.py`, `knowledge_graph/store.py` | No-RAG, vector, graph, hybrid; retrieval module, not a separate HTTP server |
| Graph schema and incident mapping | `knowledge_graph/schema.cypher`, `knowledge_graph/canonical_incidents.py` | Source/demo graphs and authorized canonical incident topology; public route belongs to Student 4 |
| Agent/tool contracts | `rag/tools.py`, `rag/tool_contracts.py`, `threat_intel/tools.py`, `contracts/jsonschema/` | Validated Evidence or sanitized errors; deadlines, fixed graph queries and ID propagation |
| Source ingestion and protection | `rag/manifest.py`, `rag/intake.py`, source import/staging modules | Pinned inputs, hashes, filters and review controls; no automatic source approval |
| Retrieval comparison | `evaluation/retrieval.py`, `evaluation/reviewed_runner.py`, `evaluation/grounding.py`, `evaluation/answer_capture.py` | Recorded development metrics and final-evaluation tooling; independent judgments still required |

The development corpus contains nine project-authored MITRE-linked summaries and
synthetic incidents. Official preview data contains nine ATT&CK techniques in 23
chunks, 20 malware records with 20 USES relationships, six CWE records and two CVE
records with provider-attributed CWE assertions. These are selected, pinned
subsets, not a complete ATT&CK/CVE/CWE/NVD database. Official content still has
`pending_source_review` and `pinned_snapshot_matched`, with no review date; matching
hashes do not grant independent approval. Default authored summaries retain
`development_source_checked`, `manifest_matched` and a required review date.

Controls include typed inputs/outputs, bounded retrieval and graph projections,
source filters, provenance checks, fixed/parameterized graph queries, safe error
messages and worker deadlines. They do not establish complete poisoning or prompt
injection protection, real DB authorization, immutable auditing or model accuracy.

See [historical implementation/source results](Aya_student3_current_status.md),
[3 December service validation](Aya_final_integration.md),
[canonical graph wiring](Aya_canonical_incidents.md),
[final dataset runner](Aya_reviewed_evaluation_runner.md) and
[model-answer workflow](Aya_model_answer_evaluation.md).

## Recorded retrieval results

The 3 December comparison used the same 12 project-authored development cases,
nine-document corpus and k=3 in all modes:

| Mode | Recall@3 | MRR@3 |
| --- | ---: | ---: |
| No-RAG | 0.0000 | 0.0000 |
| Vector | 0.9583 | 0.9444 |
| Graph | 1.0000 | 0.9583 |
| Hybrid | 1.0000 | 1.0000 |

No-RAG returns no Evidence, so its retrieval scores are expected to be zero. These
are development relevance results, not held-out classification scores or actual
SLM faithfulness. The report records data/code hashes, per-case results and local
latencies in `evaluation/results/integration_development_20261203.json`.

## 7 December follow-up

The retrieval transport probe now explicitly disables optional Qwen activation
within its own scoped environment. It restores the operator's settings afterward,
including when collection fails. This prevents inherited
`CYBERSOC_ENABLE_QWEN=true` from invoking a real model during a test documented as
using synthetic classification/confidence. It does not disable Qwen in the real
application or provide the verified metadata missing from PR #12.

- Student 3 base-dependency offline suite: **380 passed, 19 skipped**. Skips are
  opt-in integration tests and the optional SQL dependency check.
- Shared integration diagnostic: **6/6 passed**, including OpenAPI consistency.
- Direct backend OpenAPI check: **1 passed, 1 PostgreSQL variant skipped**.
- Provenance conditional-state regression matrix passes; PR #7 changes only the
  generated OpenAPI and frontend type files, preserving the accepted five content
  kinds, state enums and optional/null date. Cross-field rules remain Python
  validators, not guarantees supplied by TypeScript alone.
- Selected Student 2 tests plus the updated probe tests on an isolated PR #12
  checkout: **82 passed, 1 live-test skip**. This combined count is not a claim to
  reproduce every test in Rihab's reported 78-test selection.
- Real Qdrant/Neo4j transport against isolated PR #12 plus the probe fix: **8/8
  checks passed**, two cases per mode. Full Evidence/provenance and supplied trace
  survived backend validation and temporary SQLite storage. The surrounding Qwen
  flag was `true`, classifier calls were explicitly guarded and remained zero,
  and the original flag was restored.

The earlier full-service Student 3 run remains **395 passed on 3 December**; that
historical count is not presented as a new full-service run of this revision.
Receipts are in `evaluation/results/integration_services_20261203.json` and
`evaluation/results/integration_followup_20261207.json`. All checks here are local
Windows checks; the new unpublished revision has not run in hosted Ubuntu CI.
No SLM inference, response action or independent source approval occurred in this
follow-up. No public API, shared result schema or teammate implementation changed.

## Inputs that unlock completion

| Needed input | Owner | Student 3 action once available |
| --- | --- | --- |
| Accepted deployment configuration and independent source review | Team maintainers/reviewers | Resolve comments and freeze reviewed versions; PRs #7/#8 are already merged |
| Authorized backend ingestion hook using canonical snapshots | Backend/infra owner | Verify the implemented incident adapter using actual persisted input |
| Agreed handling of missing verified classification/confidence | Student 2 and Student 4 / model owner | Recheck the full pipeline after their provider or review-state contract is accepted |
| Incident graph/evidence API and authenticated UI route | Student 4 / API owner | Verify graph payloads and actual incident access checks |
| Pinned running SLM server and inference settings | Model/infra owner | Capture genuine answers with the frozen evidence/configuration |
| Independently authored/adjudicated final incident cases | Evaluation owner and independent reviewer | Freeze the final split and run comparisons; do not tune on final labels |
| Completed source and actual-answer support reviews | Independent reviewers | Record decisions, aggregate judgments and document limits |
| Deployment permissions/secrets/resource controls and audit integration | Infrastructure/security owners | Verify least privilege and module failures in the shared environment |

Aya still owns integration fixes and final retrieval/evidence evaluation after
these inputs arrive. Keep official features opt-in until independent source
acceptance. Logical graph namespaces do not enforce DB authorization. The
canonical adapter supplies a service-level implementation, not a wired public
route or automatic replacement of the existing demo/source retrieval graph.

RAG similarity/rank-fusion scores do not supply calibrated confidence in an
incident classification. The current shared contract requires confidence for a
`completed` investigation and has no `needs_review` investigation status. Student
2/4 must agree on a review outcome and its persistence/API/UI behavior, or supply
a genuinely validated metadata provider. Do not bypass the guard with a constant,
retrieval score or the transport fixture. No independent classifier calibration
is claimed by Student 3.

## Acceptance sequence after review

1. Start from the shared integration branch containing PRs #7/#8, review this
   small Student 3 follow-up and freeze contracts/configuration. Old stacked Aya
   branches do not need separate merges into that shared branch.
2. Demonstrate one real authorized incident through backend, agents, retrieval,
   model explanation and UI evidence/graph display.
3. Run the frozen independent evaluation and human support review. Report
   failures and abstentions explicitly; keep final labels separate from tuning.
4. Verify approval, controlled execution and audit with the responsible owners.
5. Replace pending report sections with genuine results and record the team's
   maximum-five-minute demo. The synthetic module demo is only one segment.

Until these dependencies arrive, maintain the branch and answer review questions;
do not manufacture final data, approvals, model answers or integration results.
Optional NVD/reputation providers and broader corpora can remain future work.

## Publication and demo

The follow-up remains local on the existing `feature/aya-final-integration`
branch, fast-forwarded to the accepted shared base. No extra named branch or
merge into main was created, and no new commit or push was made by the assistant.
After Aya reviews and publishes it, target the common integration branch again.
Saber's one-off CLI setup remains valid; the RAG CLI does not need to stay alive.

The module demo and report are ready as prototype segments. The final team demo
must show the authorized alert-to-investigation-to-human-review path, the UI and
graph where wired, and controlled execution/audit with their owners, within the
five-minute limit. Label synthetic data, official previews and development scores
honestly. Attach genuine final experiments once independent review is available.
