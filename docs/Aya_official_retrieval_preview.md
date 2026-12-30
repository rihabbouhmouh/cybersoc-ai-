# Official ATT&CK retrieval preview

This branch adds opt-in vector, graph and hybrid retrieval over the pinned
official ATT&CK subset. It is based on `feature/aya-student1-integration-review`;
review/merge that prerequisite first, or compare these branches to see only the
follow-up changes. The default remains the original development corpus.

## Contract notice for Students 1, 2, 4 and 5

No HTTP route, request field or retrieval mode is added. **The optional evidence
provenance contract is expanded**, so consumers with closed enums must update
before enabling the preview:

- `content_kind` additionally permits `official_attack_excerpt`.
- `review_status` additionally permits `pending_source_review`.
- `validation_status` additionally permits `pinned_snapshot_matched`.
- `reviewed_on` may be omitted/null for official preview content. It is still
  required by validation for existing reviewed development summaries.

Official excerpts cannot claim development review or supply an invented review
date. Existing development results retain their original serialization. The
generated RetrievalResult and RetrievalToolResult JSON schemas are updated
together; source filters and request schemas are unchanged. `manifest_sha256`
identifies the canonical chunk package in the official preview, not an independent
approval. Chunk IDs, source objects, offsets and license are traceable through
the pinned package in the repository.

## Explicit local opt-in

Start the existing database services and prepare the official stores using the
official import guide. From the repository root in the activated environment:

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:RETRIEVAL_CORPUS = 'official_attack20_1_preview'
python -m rag.cli query 'T1110 Brute Force' --mode vector --include-provenance
python -m rag.cli query 'T1110 Brute Force' --mode graph --include-provenance
python -m rag.cli query 'T1110 Brute Force' --mode hybrid --include-provenance
```

No private `.env` edits are needed to try it in this terminal. Agent tools inherit
this server-side environment; users/models cannot select a corpus through JSON.
Restore the baseline when finished:

```powershell
$env:RETRIEVAL_CORPUS = 'development'
```

Unknown configuration values fail explicitly. No-RAG still returns no evidence.
Changing the profile neither ingests records nor overwrites existing data.
Qdrant uses `soc_attack20_1_bge_chunks_v1`; Neo4j uses
`student3_attack20_1_stage_v1`. Both stores and returned records are checked
against the pinned package before evidence is accepted. A missing, modified or
incompatible store fails; no fallback to the other corpus/branch is performed.

## Retrieval behavior and limits

Follow-up: [official graph lexical matching](Aya_official_graph_matching.md) adds
source-derived BM25 anchors and source-diverse excerpt selection. The exact-only
behavior and initial results below are retained as the historical first preview.

Vector filtering happens before top_k. Graph preview recognizes explicit parent
technique IDs or exact official technique names, then traverses HAS_CHUNK edges
using fixed parameterized Cypher. Explicit IDs take priority. Within a technique,
chunks are ordered by source offset. Graph preview does not yet use incident IDs,
the old manually curated term anchors, semantic matching or real alert mappings.
An ordinary incident description may therefore yield no graph evidence.

Hybrid preview applies the existing reciprocal-rank fusion to the two official
branches with common chunk identities. Both branches are required. Scores are
ranking values, not calibrated attack probabilities. top_k counts chunks, so
several excerpts from one technique can reduce source diversity. The current
preview initializes resources per call and validates the small complete package;
it is not optimized production serving. Chunk token fit was verified separately;
the existing query tokenization/truncation policy still needs fuller study.

Tool workers now force UTF-8 for stdin/stdout/stderr. A Windows regression test
checks curly punctuation and non-Latin characters under a non-UTF-8 parent
environment. This fixes the official-source JSON round trip without rewriting
source text. The same pipe setting applies to threat-intelligence workers.

## Separate evaluation

While the preview is selected:

```powershell
python -m evaluation.official_preview --output .cache/official_preview_comparison.json
```

This uses the same 12 project-authored positive development cases, all four
modes and top_k=3. It records the official package/model-lock hashes separately.
Outages fail the evaluation instead of becoming misses. It is not a held-out
quality claim and does not measure answer faithfulness. The old retrieval,
abstention, robustness and latency evaluators refuse the official profile because
their report metadata describes the old development corpus. Saved baseline
reports are not replaced or regenerated as official results.

Recorded results in `evaluation/results/official_preview_development.json`:

| Mode | Recall@3 | MRR@3 |
| --- | --- | --- |
| No-RAG | 0.0000 | 0.0000 |
| Vector | 0.9167 | 0.6806 |
| Graph | 0.0000 | 0.0000 |
| Hybrid | 0.9167 | 0.6806 |

All 48 direct-service calls completed. The official graph returned no evidence
for these natural-language incident descriptions because its exact name/ID
anchors did not match. No lookup terms were added to improve these scores.
Hybrid therefore did not improve over vector. These results do not justify
replacing the baseline; source-aware graph matching and source diversity need
further development and independently reviewed evaluation. Model/resource setup
and validation are included in the descriptive timings; this was not a load
benchmark. The separate JSON tool smoke report confirms all four mode envelopes
and official provenance work for the explicit `T1110 Brute Force` test query.

The preview remains review pending. Do not treat successful tests as source
approval, real incident integration, complete MITRE coverage or production
authorization. NVD/CWE and official malware relationships remain separate work.

Validation at this checkpoint: **232 tests passed**, including live graph and
cached embedding checks; four JSON tool modes passed the official-source smoke
check. The private `.env` was not changed and the baseline remains the default.
