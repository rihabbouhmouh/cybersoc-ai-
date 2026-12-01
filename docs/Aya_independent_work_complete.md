# Student 3: independent preparation and team acceptance

The planned independent implementation is ready for review. No further source
providers or features are needed before the team integrates this scope. This is
not acceptance of a finished SOC platform or the final experimental study.

## Ready for handoff

- Four retrieval modes with typed tools, filters, provenance, safe failures and deadlines.
- Qdrant ingestion, Neo4j schemas and synthetic incident graph examples.
- Pinned ATT&CK/CWE/CVE imports and opt-in source/relationship retrieval previews.
- CVE enrichment, ingestion inspection/review controls and pinned embedding guards.
- Incident graph payload/helper for the proposed Student 4 route.
- Development comparisons, negative cases, source checks, operational smoke and CI scaffolding.
- Frozen reviewed-dataset runner plus real-model answer capture and claim-review tooling.
- Current report, integration notes and a synthetic Student 3 demo.

See [current implementation and limits](Aya_student3_current_status.md),
[branch review order and contracts](Aya_student3_handoff.md),
[final dataset runner](Aya_reviewed_evaluation_runner.md) and
[model-answer workflow](Aya_model_answer_evaluation.md).

## Inputs that unlock completion

| Needed input | Owner | Student 3 action once available |
| --- | --- | --- |
| Branch/contract/source review and accepted configuration | Team maintainers and consumers | Resolve comments and freeze the accepted versions |
| Canonical incident/entity IDs and an authorized intake path | Backend/infra owner | Map real entities and ingest agreed incident relationships |
| Real agent tool calls and error handling | Agent owner | Exercise retrieval/TI deadlines, evidence and failure paths |
| Incident graph/evidence API and authenticated UI route | Student 4 / API owner | Verify graph payloads and actual incident access checks |
| Pinned running SLM server and inference settings | Model/infra owner | Capture genuine answers with the frozen evidence/configuration |
| Independently authored/adjudicated final incident cases | Evaluation owner and independent reviewer | Freeze the final split and run comparisons; do not tune on final labels |
| Completed source and actual-answer support reviews | Independent reviewers | Record decisions, aggregate judgments and document limits |
| Deployment permissions/secrets/resource controls and audit integration | Infrastructure/security owners | Verify least privilege and module failures in the shared environment |

Aya still owns integration fixes and final retrieval/evidence evaluation after
these inputs arrive. Keep official features off until their contracts/sources
are accepted. Source hashes do not grant approval; logical graph namespaces do
not enforce authorization. Current source-derived development scores do not
measure held-out quality, real incident correctness or model faithfulness.

## Acceptance sequence after review

1. Review/merge the stacked branches and freeze contracts/configuration.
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

## Recorded local verification

On 2026-11-14, the full suite passed 336 tests with live Neo4j and cached embedding
integration enabled. All seven baseline status checks passed. The native SLM
server was unavailable; only transport fixtures and a failure-path packet smoke
were exercised for answer capture. Shared exported JSON schemas are unchanged.
These are local module checks, not hosted CI, final quality or team acceptance.
See evaluation/results/answer_capture_packet_smoke.json for the sanitized smoke.

The Windows worker cleanup fix and new evaluation tooling are reviewable on
feature/aya-answer-evaluation-handoff. Team notice: public payloads/API routes
are unchanged; worker cleanup now targets owned descendants and needs the normal
OS permission to terminate those processes. Review the new operator workflow
and allow startup/cleanup time around the configured work deadline.
