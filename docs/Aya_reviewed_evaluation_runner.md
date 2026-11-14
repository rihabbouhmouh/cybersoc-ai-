# Frozen-dataset retrieval evaluation runner

Branch `feature/aya-reviewed-evaluation-runner` follows `feature/aya-student3-handoff`.
This implements evaluation mechanics without requiring teammates to approve the
code first. It does not supply independent test data or generate final study
results. Existing runtime, HTTP/JSON contracts and defaults are unchanged.

## Scope and review boundary

The runner compares all four modes on one supplied technique dataset, using
the existing candidate format from Aya_evaluation_data_review.md. Both answerable
and unanswerable cases are required. Labels must use the nine known technique
IDs; normalized overlaps, duplicate cases, unknown labels and similarity flags
block freezing. The current scope is the common development or official ATT&CK
technique corpus. Malware/vulnerability switches must be off so modes do not
receive different knowledge scope.

The older candidate review worksheet is not treated as approval. This runner
has a separate freeze-bound attestation with decision ready_for_evaluation,
reviewer alias/date/rationale and completed label/split-history/incident-family
checks. A pending template cannot run. These are supplied declarations, not
authenticated identity, independent approval or proof that labels are correct.
Every report keeps independent_review_verified=false and approval_granted=false.
Only the team can substantiate a final held-out claim through genuine review.

## Prepare a packet

Use public/synthetic cases or data authorized for the study. Packets retain full
candidate queries, so keep them under ignored .cache or controlled private storage;
do not commit real SOC logs, credentials, reviewer details or confidential cases.
The report omits query/evidence text and reviewer aliases, but still contains
case IDs and metadata. Hashes are consistency checks, not anonymization.

```powershell
$env:RETRIEVAL_CORPUS = 'official_attack20_1_preview'
$env:OFFICIAL_MALWARE_GRAPH = '0'
$env:OFFICIAL_VULNERABILITY_GRAPH = '0'
python -m evaluation.reviewed_runner freeze --candidate .cache/final_candidate.json --packet .cache/final_packet_v1 --profile official_attack20_1_preview --top-k 3 --deadline-seconds 30
```

Freeze is offline and does not call models/databases. It copies candidate.json
without changing its pending label status, writes freeze.json and creates a blank
attestation_template.json. The packet directory must be new. A write failure may
leave a partial packet; inspect it and use a fresh path instead of silently
repairing it. The source candidate is not modified.

The freeze binds exact candidate bytes, inspection/baseline hashes, profile,
top_k, tool deadline, source/model pins, Python/platform/package versions, code
and schema fingerprints, plus a hashed backend selection. URL credentials/query
parameters and authentication secrets are not included in that selection hash.
The hash does not establish equivalent permissions or deployment security.
Database server binaries, machine load and complete transitive/deployment state
are not frozen by this packet; record and control those separately for the final
experiment with the infrastructure owner.
Source code hashes normalize Git line endings; candidate/baseline bytes are
otherwise exact, so reformatting data invalidates a packet. Dependency availability
is recorded; freezing does not certify that every runtime/backend is operational.

After an actual assessor reviews the frozen candidate, copy the template to a
separate attestation.json and fill it truthfully. Set the decision and checks
only when performed. Do not manufacture an independent review to run examples.
This schema is internal offline evaluation metadata, not a shared service API.

## Execute the fixed comparison

With prepared stores/pinned model and the same selected profile:

```powershell
python -m evaluation.reviewed_runner run --packet .cache/final_packet_v1 --review .cache/attestation.json --output .cache/final_evaluation_v1.json
```

Run accepts no profile/top_k override: configuration comes from the freeze.
Inputs, review binding and source state are checked before tool calls and again
after them. Changed data, code, packages, configuration or source pins block
the report; create/review a new packet for a genuine revision. The old completed
report is never overwritten. Invalid output paths or failed consistency checks
may leave no new report; never treat an older file as a completed new run.

Queries reach the real JSON tool boundary with fresh request IDs, common
correlation and synthetic evaluation incident IDs. Relevance labels never become
source filters, query terms or graph anchors. Authorization and real incident
identity are separate team integration concerns.

## Scoring and failures

- Answerable cases: source-deduplicated Recall@k and reciprocal rank/MRR@k.
- Unanswerable cases: nonempty-context rate, not positive-only recall and not
  a model-answer hallucination or refusal score.
- Tool errors: explicit codes and counts, never retrieval misses. Any mode with
  an error has null quality rates; successful rows cannot conceal failed cases.
- Timing: per-call elapsed time and all-outcome p50/p95, including startup.
  One fixed-order sequential pass is descriptive, not a capacity/throughput study.

A completed diagnostic report with tool errors exits 1. Invalid packets, malformed
responses or source drift fail without a new completed report. Other modes are
not silently substituted. These tools measure retrieval only; actual model
answer faithfulness still needs generation and the separate support-review flow.

## Validation without fabricated final results

Unit tests use explicit synthetic fixture reviews and fake tool outputs to check
metric separation, no label-to-filter leakage, outages, changed inputs and source
drift. They are not experimental results. A real CLI packet smoke used authored
cases, froze the packet and confirmed its incomplete attestation was rejected
before evaluation. No held-out scores or independent approval were generated.
The sanitized record is evaluation/results/reviewed_runner_packet_smoke.json.

Validation at this checkpoint: **304 tests passed** with live graph and cached
embedding checks enabled. The full suite ran outside the Windows sandbox after
existing subprocess-deadline tests stalled during sandbox pipe cleanup. The
seven focused runner tests passed inside the sandbox. No final/held-out scores
were generated and shared runtime/API schemas remain unchanged.
