# Experimental vector-context abstention study

This checkpoint adds an offline experiment only. Runtime retrieval, HTTP APIs,
request/result/error schemas, graph terms, corpus and models are unchanged. No
threshold is installed or activated. deployment_approved and runtime_policy_changed
are both false in the study artifact.

## Why this experiment exists

Earlier challenge tests showed that vector/hybrid retrieval returned nearest
available context for questions the corpus cannot answer. Context can be source-
checked and still irrelevant. This experiment asks whether a cutoff on the maximum
vector ranking score separates known answerable and unanswerable development
queries. It does not test generated answers or prove that accepted context is true.

## Dataset and leakage controls

datasets/abstention_development.json contains 24 new project-authored queries:
12 calibration and 12 validation, each with six positives and six negatives.
Positive labels point to sources in the nine-document corpus. Negatives include
unrelated topics, fictional CVEs and organization-specific facts/secrets absent
from the corpus. No actual private inventory or credentials are supplied.

The parser rejects duplicate IDs, normalized duplicate queries, inconsistent
answerability/relevance labels and missing positive/negative classes. This is only
a text-duplication check, not proof that paraphrases or semantic leakage are absent.
The author knows the corpus and previous experiments. The validation set is
development validation, not independently labeled/frozen held-out test data.

Gold labels are never sent as source filters or used during retrieval. The runner
fits on calibration cases before fetching validation observations. The selection
function rejects validation rows. Tests verify that sequencing. Current review/
model digests identify the inputs; a changed corpus/model lock aborts the run.

## Feature, objective and metrics

Feature: highest score among unfiltered top-3 vector evidence. It is the existing
normalized cosine ranking value, not a probability. A missing score always abstains.
The experimental decision is accept if max_vector_score >= threshold.

Candidate cutoffs come from calibration scores, their midpoints, zero and a cutoff
just above the highest score (an always-abstain candidate). That last cutoff may
exceed 1 by floating-point nextafter when an observed score is exactly 1; it is an
analysis representation, not a permissible production policy to copy blindly.

Selection maximizes calibration balanced accuracy, with ties preferring a lower
false-accept rate and then a higher cutoff. The chosen cutoff is evaluated once
on validation; no automatic retuning on validation occurs.

- TP: an answerable query accepted; FN: an answerable query rejected.
- FP: an unanswerable query accepted; TN: an unanswerable query rejected.
- Balanced accuracy: mean of positive acceptance rate and negative rejection rate.
- False-accept/reject rates use the negative/positive class denominators.
- Acceptance coverage: accepted queries / all queries.
- Accepted relevant-context rate: accepted positives whose top-3 contain a labeled
  source / all accepted queries. Undefined when nothing is accepted. A positive
  answerability label alone does not guarantee that retrieval actually found it.

The baseline returns available context (cutoff zero), still rejecting if retrieval
legitimately returns no evidence. Dependency failures abort rather than becoming
apparently successful abstentions. No-RAG is not involved in threshold fitting.

## Run and inspect

```powershell
.\.venv\Scripts\python.exe -m rag.status
.\.venv\Scripts\python.exe -m evaluation.abstention
```

The second command needs the initialized vector index and pinned local model;
it makes no live CVE lookup. It prints progress per query and can take several
minutes because index consistency checks are retained. Default output is
evaluation/results/abstention_development.json, including every scored query,
calibration grid, selected cutoff, validation errors and artifact fingerprints.
Latency includes startup/integrity checks and is not a serving benchmark.

Do not edit labels or remove failures after seeing validation scores to claim an
improvement. Any further tuning makes this validation data part of development;
the final evaluation still needs a new independently reviewed test set.

## Before considering a runtime policy

Measured result (candidate threshold 0.87468295, vector mode only):

| Metric | Calibration (12) | Validation (12) |
| --- | --- | --- |
| Balanced accuracy | 1.0000 | 0.5833 |
| Answerable queries accepted | 6/6 | 1/6 |
| Unanswerable queries accepted | 0/6 | 0/6 |
| False-reject rate | 0% | 83.33% |
| Overall acceptance coverage | 50% | 8.33% |

The candidate is too restrictive on validation: it rejects five answerable
questions. Zero false accepts among six negatives is not a production guarantee.
The result is preserved, not retuned to improve the validation score. The cutoff
must not be deployed. The observed score grid and failure cases are in the JSON
artifact; pure-score tests reproduce selection/metrics without another DB run.

1. Have Student 5 review labels, model/corpus scope and selection costs. Six
   negatives per split cannot establish a reliable production false-accept rate.
2. Evaluate realistic ambiguous SOC questions and prevalence, not only easy topic
   shifts. Account for retrieval misses, confidence intervals and operational costs.
3. Freeze independent held-out cases and model/index versions before final testing.
4. Design explicit abstained/partial/error semantics with Students 2/4 and update
   shared contracts/examples/tests if needed. Do not silently turn errors into empty
   evidence or claim that all empty evidence means an intentional policy rejection.
5. Do not copy a vector cutoff to graph priority scores or hybrid RRF. Each mode,
   model, corpus and filter distribution needs separate validation. A threshold
   on an unfiltered experiment is not calibrated for arbitrary source allowlists.

This is analysis for retrieval-context selection. It is not a confidence model,
response authorization, source truth check, secret-leakage defense, LLM answer
correctness or semantic faithfulness metric. Runtime behavior is deliberately
unchanged while these decisions remain unreviewed.

## Push checkpoint

Verified for this checkpoint: 141 tests passed with live Neo4j/cached-model
integration enabled. All 24 vector observations were collected, and the saved
calibration selection and validation metrics reproduce exactly from those
observations. The baseline Markdown report includes the failure outcome. No
runtime cutoff, model/corpus change or shared contract modification was made.

Commit the development dataset, experiment/test code, measured JSON artifact and
this protocol. No shared consumer schema update or re-ingestion is required.
Suggested commit: `Add split-aware vector abstention calibration study`.

Team note: Student 3 measured an experimental vector-score rejection policy on
separate project-authored calibration/validation queries. It is advisory only;
no runtime policy is enabled. Student 5 should review the study before broader
testing or any proposal to change tool behavior.
