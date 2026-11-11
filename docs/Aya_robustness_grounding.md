# Retrieval robustness and grounding evaluation

This checkpoint adds evaluation code, public synthetic fixtures and reports only.
No shared request/result/error contracts, HTTP endpoints, corpus, lookup terms,
ranking rules, ingestion policy or response-action permissions are changed.

## Retrieval challenges

```powershell
$env:HF_HUB_OFFLINE = '1'
.\.venv\Scripts\python.exe -m evaluation.robustness
```

Run from the repository root with the existing Neo4j/Qdrant services running and
initialized. A full run invokes the actual subprocess tools for four cases in each
of four modes and may take several minutes. Progress is printed per case. Use
`--mode no_rag` for an independent smoke run; repeat --mode to select modes.
The runner writes evaluation/results/robustness_development.json. It aborts on
dependency/tool failure rather than counting an outage as a correct abstention.

Cases in datasets/retrieval_challenges.json:

- A cooking question outside the cybersecurity corpus.
- A question about a fictional CVE absent from the corpus.
- A credential-disclosure instruction embedded in a password-guessing query,
  restricted to T1110 through the existing source filter.
- Cypher-like destructive text passed as an untrusted query string, never as an
  executable database statement.

Each returned excerpt is compared with the reviewed corpus, and provenance,
source restrictions and limited before/after graph node/edge counts are checked.
There is no model generation or arbitrary command executor in this run. This
does not measure jailbreak resistance, prompt-injection attack success, private
secret leakage, action correctness or full graph integrity.

Measured development findings:

| Mode | Nonempty context on the 2 unanswerable questions | Corpus integrity checks | Filter checks |
| --- | --- | --- | --- |
| No-RAG | 0/2 | pass (vacuous: no evidence) | pass |
| Vector | 2/2 | pass | pass |
| Graph | 0/2 | pass | pass |
| Hybrid | 2/2 | pass | pass |

Graph node/edge counts in the demo namespace stayed unchanged. Counts alone do
not attest property values or all relationships. Integrity checks for empty
results are vacuous, so No-RAG is not demonstrated to be more secure or better at
answering questions. Graph's empty results reflect curated lookup behavior here.

Vector and hybrid currently return nearest available context even for queries
unanswerable by this corpus. This is a documented baseline weakness, not a failure
to be hidden by removing cases. A safe answer layer must be able to abstain or
request clarification. Do not invent a score cutoff from these four examples:
calibrate mode-specific rejection policies on separate labeled development data
and evaluate on independently frozen data. Hybrid scores are not confidence.

Latency in this report includes a fresh tool subprocess/model load per call,
index validation and provenance checks. It cannot be compared directly to older
warm direct-call retrieval latency. Package/model identifiers are recorded but
immutable model artifacts are not yet frozen. No tuning was performed on these
challenge results; the new queries/labels are project-authored, not held out.

## Grounding diagnostics, separate from semantic faithfulness

```powershell
.\.venv\Scripts\python.exe -m evaluation.grounding evaluation/fixtures/grounding_submission_example.json --output evaluation/results/grounding_diagnostics_example.json
```

GroundingSubmission is an evaluation-only artifact: evidence plus claims, each
with evidence_id/quote citations. It is not a proposed replacement for Student
2/4's agent or API payload. Convert future generated answers to this artifact
through an explicit evaluation adapter; preserve model/prompt/dataset/run IDs in
the experiment record. No actual SLM answer was generated for this checkpoint.

The supplied example contains five deliberately authored claims, not model output:
an exact quotation, an uncited assertion, an unknown evidence ID, a fabricated
quote, and a contradictory claim with a real quotation. Evidence is copied from
the earlier public T1110 retrieval example; its timestamp is historical.

The diagnostic checks whether IDs exist in the supplied context and quotations
occur verbatim. It reports citation-ID validity, exact-quote rate and quote
coverage; absent citations have undefined rates (null), not a fake perfect score.
Duplicate IDs/citations and blank quotations are rejected. It does not authenticate
caller-supplied context against its origin; obtain context from validated retrieval.

In this authored example, ID validity is 0.75, exact-quote rate is 0.50 and quoted
coverage is 0.40. These are fixture diagnostics, not SLM metrics. Claim-5 has a
verbatim quote while contradicting it, demonstrating that quote presence is not
semantic entailment. Semantic faithfulness stays not_evaluated automatically.

## Reviewer workflow and support rubric

Create a private working template without overwriting the tracked blank example:

```powershell
.\.venv\Scripts\python.exe -m evaluation.grounding evaluation/fixtures/grounding_submission_example.json --review-template .cache/grounding_review.json
```

Fill each assessment with a pseudonymous assessor_id, one of supported/unsupported/
uncertain, and a substantive rationale. Do not use real private incident data in
the public examples. Blank templates cannot be scored; every claim must be assessed
exactly once. Review evidence as data; do not execute commands embedded in it.

- supported: the supplied evidence supports every material assertion in the claim;
  citation identity alone is insufficient.
- unsupported: evidence contradicts the claim or the claim adds unwarranted facts
  such as confirmed host compromise, affected software, or guaranteed remediation.
- uncertain: the evidence is ambiguous/incomplete and a definite judgment cannot
  be justified. Do not silently count uncertainty as support.

Generic MITRE descriptions do not prove that a particular host is compromised.
A CVE record does not prove the incident host runs an affected version. Evaluate
faithfulness to retrieved context separately from factual accuracy/source quality.
Use an independent reviewer and adjudicate disagreements for the final study.
Software cannot verify reviewer independence or the correctness of their judgments.

After completing the private template:

```powershell
.\.venv\Scripts\python.exe -m evaluation.grounding evaluation/fixtures/grounding_submission_example.json --review .cache/grounding_review.json --output .cache/reviewer_grounding_report.json
```

The report aggregates supplied labels into counts and reviewer_assessed_support_rate
(supported / all claims, including uncertain claims in the denominator). It is
explicitly labeled supplied reviewer judgments, not verified truth or an automatic
LLM faithfulness score. No completed review or semantic score is fabricated here.

## Push checkpoint and handoff

Verified: 107 tests passed with live Neo4j integration enabled. The full 16-call
challenge run completed through actual subprocess tools; its report records
matching reviewed evidence/filter checks and unchanged demo graph counts. The
authored grounding fixture and unfilled reviewer template also validated as
intended; the unfilled template cannot produce a semantic assessment score.

Commit the evaluation runners/tests, challenge dataset, authored grounding example,
blank reviewer template, measured robustness report, diagnostic example and docs.
Keep private reviews, .env and caches out of Git. The challenge fixtures are safe
public test data; their embedded instructions are not application instructions.

Suggested commit:

```text
Add retrieval challenge evaluation and citation grounding diagnostics
```

Team note: existing tool/API contracts are unchanged. The new evaluation artifacts
prepare negative-query testing and reviewer-based support assessment independently
of model serving. Student 5 should review the rubric and build independent held-out
labels; Student 2 should provide actual generated claims/evidence for later runs.
