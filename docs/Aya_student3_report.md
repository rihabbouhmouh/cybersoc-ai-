# Aya — Student 3 retrieval, graph and threat-intelligence baseline report

## Scope and implementation

This report describes Student 3's independently executable prototype. It is not
the final team report or a completed SOC platform. No Qwen/Phi generation,
LangGraph investigation, dashboard, approval or response execution is demonstrated.
The backend's basic health endpoints do not certify retrieval readiness.

Implemented: one typed No-RAG/Vector/Graph/Hybrid retrieval interface; Qdrant
ingestion and a proposed Neo4j entity/relationship schema; source-linked public
fixtures and review gates; RAG/KG/CVE tools with validated JSON and explicit
errors; filtering and opt-in provenance; a pinned embedding baseline; local
status/telemetry; development evaluation and reviewer grounding scaffolding.

The current corpus contains 9 project-authored MITRE summaries. Graph incidents and
the CVE-2099-0001 graph node are fictional. CVE enrichment fixtures are separate
source-linked summaries; optional live lookups are not automatically ingested.

## Retrieval experiments

The recorded positive comparison uses 12 development
queries, 9 documents and k=3. Queries/relevance labels
were authored with knowledge of the corpus; graph lookup terms overlap that
vocabulary. This is not an independent held-out benchmark. No terms/labels were
changed to hide the reported failure cases.

| Mode | Recall@3 | MRR@3 |
| --- | --- | --- |
| no_rag | 0.0000 | 0.0000 |
| vector | 0.9583 | 0.9444 |
| graph | 1.0000 | 0.9583 |
| hybrid | 1.0000 | 1.0000 |

These are historical baseline runs, before later integrity/observability guards.
Their latency must not be described as current serving performance. No-RAG recall
is zero by definition for retrieved evidence, not a statement about LLM answers.
Hybrid fetched a larger candidate pool before equal-weight RRF; these runs do
not isolate fusion from candidate-depth effects or establish general superiority.

## Negative and adversarial development cases

There are 4 additional cases per mode, including 2
questions unanswerable by this corpus and untrusted-instruction/query strings.
The actual tool boundary was used.

| Mode | Nonempty context rate on 2 unanswerable questions |
| --- | --- |
| no_rag | 0% |
| vector | 100% |
| graph | 0% |
| hybrid | 100% |

Vector/hybrid lack a calibrated abstention policy: nearest context may be
irrelevant. Returning empty context is not automatically a correct generated
answer, nor proof of security. Returned excerpt/manifest and filter checks passed;
demo graph counts stayed unchanged. There was no LLM in this test, so prompt-
injection/jailbreak success, actual secret leakage and action correctness are
not measured. Count equality is not full graph attestation.

## Offline abstention development study (not deployed)

A separate study used 12 calibration and 12 validation queries, with six positives
and six negatives per split. Both sets are project-authored development data,
not independent final tests. Selection was fixed before validation was collected;
gold source labels were not passed as retrieval filters.

The chosen normalized vector cutoff was 0.87468295.
Calibration balanced accuracy was 1.0000; validation balanced
accuracy was 0.5833. Validation accepted 1 of
6 answerable queries and 0 of 6
unanswerable queries. Rejecting 5 answerable queries makes this candidate
too restrictive. A tiny observed zero false-accept count is not a safety guarantee.

The failure is retained and no runtime cutoff is enabled. This feature/threshold
cannot be transferred to graph priorities or hybrid RRF. See
[study protocol](Aya_abstention_study.md) and evaluation/results/abstention_development.json.

## Evidence support and faithfulness

Citation diagnostics detect unknown IDs and fabricated quotes in an authored
five-claim fixture. A contradictory claim with a real quote intentionally passes
the mechanical quote check. Consequently no automatic semantic faithfulness score
is claimed. An unfilled reviewer template and explicit support rubric are provided.
Actual generated claims, independent judgments, adjudication and held-out data
are required before reporting model faithfulness or model comparisons.

## Reproducibility and controls

Embedding: BAAI/bge-small-en-v1.5, 384 dimensions, CPU FastEmbed baseline. Exact
artifact revision/hashes and selected runtime versions are locked. Same-machine
parity checks found max difference 0.0
for the smoke query and 0.0 for 9
documents. This does not establish cross-platform bitwise determinism, independent
model approval or a complete transitive/container lock.

Review gates reject unreviewed corpus changes and stale index metadata.
Candidate intake now offers metadata-only private review packets and explicit
public-content retention, with heuristic risk flags. It never auto-approves or
promotes data; see [intake workflow](Aya_candidate_intake.md).
Queries
are fixed/parameterized; source filters precede top_k. Tool errors are sanitized;
worker timeouts have platform startup/shutdown limitations. Retrieved text remains
untrusted data. Local telemetry is opt-in, pseudonymized and best-effort, not
immutable production auditing. Database-level least privilege and incident
authorization remain deployment/integration requirements.

## Artifacts and reproducibility commands

From the repository root with the initialized local services and cached model:

```powershell
.\.venv\Scripts\python.exe -m rag.status
.\.venv\Scripts\python.exe -m rag.demo --output .cache/student3_demo.json
.\.venv\Scripts\python.exe -m evaluation.report
```

See [demo/handoff runbook](Aya_integration_demo.md),
[progress checklist](Aya_progress.md),
[grounding and robustness protocol](Aya_robustness_grounding.md),
[model lock](Aya_embedding_lock.md) and [tool operations](Aya_tool_operations.md).
Raw experiment JSON is in evaluation/results/. Rebuilding this report reads those
artifacts; it does not rerun experiments or upgrade historical results to the
latest code. The comparison loader rejects mixed datasets/corpora/k/cases and
stale summary files.

Artifact fingerprints (canonical JSON SHA-256, not signed attestations):

```json
{
  "no_rag": "bb8f2035c58c7120351df53e9fe03ad7492c001b9934df8884029ab358b86e67",
  "vector": "5a1f134f28a24cd43fbc9b00dfb7ee69f4a568443bae32193213f15a343aae90",
  "graph": "0f36e311b1b7a56650c0a10ce00bcf6c082db3c07e5cf05cd3747b91acf2cac4",
  "hybrid": "90a8fef6c2360043960e060580d0edab9e386c6653bee43633fc1b79e4bee3e6"
}
```

## Remaining acceptance and team handoff

Team review/freeze of contracts and schema; real incident integration with
Students 2/4; deployment/telemetry with Student 1; independent model/dataset review
and broader evaluation with Student 5; calibrated rejection, fuller ingestion
review/quarantine and final end-to-end demo remain pending. Source/citation
checks alone do not solve hallucination, poisoning or excessive agency.
