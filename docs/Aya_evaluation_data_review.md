# Candidate evaluation data and independent review

Follow-up: [frozen-dataset runner](Aya_reviewed_evaluation_runner.md) now supports
source-bound comparison after a separate supplied review attestation. The original
worksheet below still grants no approval and is not consumed as authorization.
No independent data or final held-out result is fabricated by that tooling.

The existing retrieval, robustness and abstention datasets were written during
development. Their metrics are development results, not independent held-out
performance. `evaluation.dataset_review` prepares a candidate for human review;
it does not declare a test set independent, execute retrieval or approve labels.

## Prepare a private candidate

Ask an assessor who has not tuned the retrieval rules to write and label public
or synthetic incident queries against the pinned corpus. Keep incident families
separate from development and calibration work. Do not include real credentials,
personal information or confidential SOC logs. Use a local ignored path such as
`.cache/evaluation_review/candidate.json` while review is pending.

Candidate JSON uses this offline evaluation format (not a retrieval API payload):

```json
{
  "dataset_version": "candidate-v1",
  "label_status": "candidate_review_pending",
  "cases": [
    {
      "case_id": "candidate-001",
      "query": "Replace this with a new incident query written by the assessor.",
      "answerable": true,
      "relevant_source_refs": ["T1110"]
    },
    {
      "case_id": "candidate-002",
      "query": "Replace this with a question the current corpus cannot answer.",
      "answerable": false,
      "relevant_source_refs": []
    }
  ]
}
```

The placeholders and labels above are format examples, not approved cases. An
answerable case needs at least one unique source ID present in the corpus;
an unanswerable case needs an empty label list. Review source content rather than
guessing labels from a query keyword. Include both answerable and unanswerable
cases in the actual experiment; the checker does not impose a class balance.

```powershell
python -m evaluation.dataset_review .cache/evaluation_review/candidate.json --output .cache/evaluation_review/inspection.json --review-template .cache/evaluation_review/review.json
```

No database, embedding model or external connection is required. Input size is
bounded, duplicate JSON keys are rejected, and query normalization folds Unicode,
case, punctuation and whitespace. Exact normalized overlaps with any of
`retrieval_development.json`, `retrieval_challenges.json` and
`abstention_development.json` are findings. Token-set Jaccard similarity of at
least 0.8 against those datasets also requires review. Candidate IDs, normalized
duplicate queries and unknown source labels are checked separately.

Exit status 0 means automated checks found no issues; **approval and verified
independence remain false**. Findings produce status 1 and an inspection report.
Invalid input produces status 1 without a new report. Older files can remain;
check the candidate SHA-256 before using a report. Inspection reports omit query
text and include fingerprints of the candidate, corpus manifest and baselines.
Candidate IDs and dataset version are copied into the report; keep them public
and non-sensitive as well.

## Human review and freezing

The blank worksheet binds review to these fingerprints. Use an alias for the
reviewer if needed. Check every relevance label against source text, assess
answerability, document how cases were authored, and inspect incident families
and paraphrases for leakage. Normalization and token similarity cannot establish
semantic disjointness or prove the authors were independent.

The worksheet is advisory: editing its decision grants no automatic approval and
no runtime command consumes it. Rerunning with `--review-template` rewrites that
path, so use a new path for a completed review. A new candidate revision needs a
new inspection and human review. Coordinate the final review with Student 5;
freeze the exact dataset, corpus, model and retrieval configuration through team
review before collecting final results. Do not tune on those final results and
then continue calling the same set held out.

The current retrieval evaluator intentionally remains development-only. This
checkpoint does not add a final-test runner or fabricate held-out metrics. Once
reviewed data exists, extend evaluation with explicit split/review metadata and
separate negative-case reporting; do not apply positive-only Recall@k to cases
with no relevant sources. Actual model-answer faithfulness additionally needs
the existing grounding submission and support-review workflow.

## Handoff

Tell Student 5 that candidate preparation now has local overlap and label checks,
but independent case writing, adjudication and final split sign-off remain
required. No API routes, shared payloads, source corpus or retrieval rules changed.
