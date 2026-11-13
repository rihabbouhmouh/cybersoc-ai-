# Hybrid-RAG checkpoint

Implementation: `rag/hybrid.py`, called through the existing `rag.service.retrieve`.
All four retrieval modes now have implementations: no_rag, vector, graph, hybrid.
This completes the first retrieval-mode baseline, not the full Student 3 scope.
There is still no LLM answer generation, live threat enrichment, production tool
authorization, held-out study or response execution in these modules.

## Run

Keep Docker Desktop and the two existing database containers running. Your cached
embedding model and already ingested vector/graph fixtures can be reused. Hybrid
adds no new package, collection, graph schema, HTTP endpoint or retrieval JSON field.

```powershell
$env:HF_HUB_OFFLINE = '1'
.\.venv\Scripts\python.exe -m rag.cli query "Repeated failed authentication and password guessing" --mode hybrid --top-k 3
.\.venv\Scripts\python.exe -m rag.cli query "Investigate this incident" --mode hybrid --incident-id demo-inc-ssh
.\.venv\Scripts\python.exe -m rag.cli evaluate --mode hybrid --output evaluation/results/hybrid_development.json
```

For a fresh local environment, follow the vector and graph guides first, including
`rag.cli ingest` and `rag.cli graph-init`. No migrations or resets are needed for
this change. Do not delete collections or volumes to enable hybrid mode.

## Fusion and score semantics

Vector cosine scores and graph priority scores have different meanings. This
implementation uses equal-weight reciprocal rank fusion (RRF), based only on
position in each branch's ranked list:

```text
raw_rrf(evidence) = sum(1 / (60 + rank_in_branch))
score = raw_rrf / (2 / 61)
```

Ranks start at 1. An evidence item absent from a branch contributes zero. The
constant 60 is a fixed baseline, not a value tuned on development results. The
normalization bounds scores to [0,1] to fit the existing Evidence contract. A score
of 1 means rank 1 in both lists, not certainty that the source or incident is true.
Rank 1 in one list alone gives 0.5 even if the other list is legitimately empty.
Do not compare hybrid scores numerically with graph/vector scores.

For a requested top_k, each branch retrieves
`min(50, max(10, 3 * top_k))` candidates before fusion. This gives fusion more
evidence to consider than truncating each branch at final top_k. The current
corpus has only nine documents, so k=3 usually retrieves all vector documents.
Candidate depth itself can affect quality: this is not an isolated test of the
fusion formula versus identical candidate sets.

Deduplication uses stable evidence_id, with at most one contribution from each
branch. Different chunks with different IDs remain separate. If the same ID has
different source_type, source_ref or text_excerpt, fusion fails rather than
silently choosing a version. Equal fused scores sort by evidence_id for a stable
order. Evidence text, IDs and retrieval timestamps are preserved; score is replaced
by the fused score. The outer request identity remains the original hybrid request.

[RRF reference](https://docs.opensearch.org/latest/vector-search/ai-search/hybrid-search/rrf/).

## Failure behavior

Both branches must succeed. A successful branch may legitimately return no
matching evidence. That differs from a timeout, unavailable database, invalid
evidence or uninitialized graph. Those failures propagate and no hybrid result
is returned. A branch result with mismatched incident/query/request identity is
also rejected.

No silent vector-only or graph-only fallback is implemented. An explicit partial
result would require a team-reviewed response status/error contract before being
enabled. The calls currently run sequentially. Connection/query timeouts remain
in the adapters; total multi-step/model execution does not yet have a cancellable
workflow deadline. Agent integration must address that separately.

## Verification and comparison

Tests cover agreement promotion, score-scale independence, bounded candidates,
duplicate suppression, empty results, deterministic ordering, conflict detection,
request ID propagation and errors from either dependency. The live CLI query
checks the real model, Qdrant and Neo4j together.

Raw per-mode development reports are under `evaluation/results/`; the latest
comparison is `comparison_development.json`. Each mode was run sequentially on
the same nine-document corpus and 12 labeled development queries, with warmup
reported separately. Corpus/query hashes and package/index metadata are in the
individual reports. These are development observations, not a final benchmark,
controlled load test or evidence-faithfulness measurement. Curated graph terms
and vocabulary overlap remain limitations. No labels or terms were changed for
this fusion checkpoint.

Latest run (35 tests passed, including live graph checks; k=3):

| Mode | Recall@3 | MRR@3 | Retrieval p50 | Retrieval p95 |
| --- | --- | --- | --- | --- |
| No-RAG | 0.0000 | 0.0000 | <1 ms | <1 ms |
| Vector | 0.9583 | 0.9444 | 4144.91 ms | 4161.99 ms |
| Graph | 1.0000 | 0.9583 | 12.29 ms | 22.33 ms |
| Hybrid | 1.0000 | 1.0000 | 4165.75 ms | 4255.21 ms |

In this development set, hybrid recovered both labels for the SSH/stolen-account
case that vector missed and ranked the expected source first for the password-
guessing case where graph tied an unrelated technique first. No tuning of terms,
labels or RRF parameters was performed after observing these results. Perfect
scores on these 12 known examples are not evidence of general SOC accuracy.

## Team notification and push

> Hybrid retrieval is ready for review. Existing HTTP APIs and retrieval JSON
> schemas are unchanged. The existing hybrid mode now combines vector and graph
> ranks using normalized equal-weight RRF. The score is a ranking value, not
> confidence, and its semantics differ by retrieval mode. Both backends must
> succeed; no silent partial fallback is returned. Candidate depth and failure
> policy are documented in docs/Aya_hybrid_rag.md. Please review these behaviors
> before connecting the orchestration tools.

Suggested commit message:

```text
Implement Hybrid-RAG fusion and compare all retrieval modes
```

Commit source, tests, documentation and measured JSON reports. Keep `.env`, model
files, credentials, database data and caches private/ignored. Nothing is pushed
automatically.
