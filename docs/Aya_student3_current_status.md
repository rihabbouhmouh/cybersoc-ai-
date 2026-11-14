# Student 3 current implementation and acceptance status

Generated from committed source snapshots and recorded results. This is a module
status report, not proof of a completed team platform or a new live verification.
The older Aya_student3_report.md remains the historical authored-corpus report.

## Implemented scope

The default development corpus has nine authored technique summaries and
synthetic incident relationships. No-RAG, vector, graph and hybrid retrieval
share typed JSON tools, filters, provenance, sanitized errors and worker deadlines.
Embedding artifacts/runtime are pinned; over-limit input is rejected before
inference. Source pinning, intake checks, local telemetry and CI scaffolding exist.

Official opt-in knowledge contains:

- 9 official ATT&CK parent techniques in 23 lossless source chunks.
- 20 malware records and 20 genuine USES relationships.
- 6 CWE records (captured API version 4.21).
- 2 full CVE records with 4 provider-attributed weakness assertions;
  3 assertions link to weaknesses in the imported subset.

All official content remains review pending. Malware graph/hybrid evidence and
explicit-ID CVE/CWE graph retrieval are separate opt-ins. Vulnerability-aware
vector/hybrid indexing is not implemented. Real host vulnerability or infection
findings are not inferred from these source relationships.

The incident graph-view helper/schema/example are ready for Student 4 review.
The current adapter reads only reviewed synthetic incident namespaces. Student 4
still owns the public route, authentication and canonical incident checks.

## Recorded official technique-only development comparison

Same 12 authored positive cases, top_k=3; two unanswerable development cases.
These are source-aware development results, not held-out accuracy or SLM scores.

| Mode | Recall@3 | MRR@3 | Unanswerable cases with nonempty context |
| --- | --- | --- | --- |
| no_rag | 0.0000 | 0.0000 | 0/2 |
| vector | 0.9167 | 0.6806 | 2/2 |
| graph | 0.8750 | 0.7361 | 0/2 |
| hybrid | 0.9583 | 0.7222 | 2/2 |

The lexical graph improvement followed observation of the exact-only preview's
failure. Labels/sources were not changed, but the set remains development data.
Two negative cases cannot establish reliable abstention. Vector/hybrid still
return context when they should not support an answer. No runtime score cutoff
was adopted; the earlier calibration/validation experiment failed to generalize.

Source-derived malware and CVE/CWE checks demonstrate tool integration only.
They reuse source knowledge as expectations and are not independent quality
benchmarks. Historical latency reports are descriptive, not controlled capacity
measurements. Actual model-answer semantic support remains unmeasured.

Final evaluation tooling now includes frozen reviewed-dataset runs and private
model-answer capture with exact evidence/prompt binding, native token budgeting
and blank human review worksheets. Transport fixtures validate the harness;
they do not establish actual model quality. Independent preparation is ready
for team review; see Aya_independent_work_complete.md for remaining owner inputs.

## Acceptance work still required

1. Review/merge the branch chain; freeze optional provenance and graph-view contracts.
2. Wire one authorized real incident through canonical backend IDs, agents, tools
   and the UI. Synthetic examples do not establish end-to-end integration.
3. Obtain independently authored/adjudicated evaluation cases and freeze a final
   split. Run the agreed retrieval configurations and review actual SLM answers.
4. Evaluate answerability/abstention without reusing final labels for tuning.
5. Enforce real database permissions, incident authorization and deployment controls;
   verify model/monitoring/Wazuh operation with Student 1.
6. Update final results and record the team's maximum-five-minute demo/report.

More source imports are optional scope decisions, not substitutes for these
acceptance steps. NVD specifically is not required by the supplied brief.
See Aya_student3_handoff.md for review order and ownership.

## Artifact fingerprints

Canonical JSON hashes identify the recorded source/result versions. They are
consistency controls, not signatures or independent review approvals.

```json
{
  "attack_chunks": "e654e830253bd05d2a41d20096919c9498c187eb13db5361e7253dc6ea462329",
  "malware": "5130d065d695b8029c8c3b88af21ab36503f90e4734d0324be59a29678df632a",
  "cwe": "9e986187e4472b400b5601a40503222d6bba99cb31b85c6b50a660893af87cc7",
  "cve": "8a0bf880d711cfaef9c8907256d9a4575e48ed18f651d1b0b002c7ed474c0322",
  "official_comparison": "cbf0b235081c8c9df0b7ab530253744ca551f551137ec9d5a51ae988fd181cfa",
  "embedding_lock": "a854bc4c1eba338cea810449ad740602af273be958cc458b34908396bc0fb498"
}
```
