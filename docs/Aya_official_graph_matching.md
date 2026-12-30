# Official graph lexical matching

Follow-up branch: `feature/aya-official-graph-matching`, based on
`feature/aya-official-attack-retrieval`. Review the prerequisite branches before
merging. This branch changes matching within the opt-in preview only; default
development retrieval, shared schemas, source records and database contents are
unchanged.

## Why this change

The first official graph preview only recognized exact technique names and IDs.
It returned no context for all 12 existing natural-language development cases.
This checkpoint adds corpus-derived lexical entry points to the graph. It does
not add query-specific synonyms, learn from relevance labels or tune a rejection
threshold to the development cases. The cases still are development data, not a
new held-out evaluation.

## Matching and traversal

`rag/graph_lexical.py` tokenizes official technique names and descriptions with
Unicode normalization and case folding. It removes ordinary English function
words and citation/URL noise and scores token overlap with standard BM25
parameters k1=1.2 and b=0.75. No stemming, embedding model or external enrichment
is used to find graph anchors. Explicit technique IDs rank first, exact names
next, followed by positive lexical matches with stable tie-breaking.

Source filters apply before anchor selection. The selected technique IDs become
parameters to a fixed Neo4j traversal:

```text
AttackTechnique --HAS_CHUNK--> AttackChunk
```

The full eligible chunk set is bounded by the pinned package and checked for
missing, duplicate or altered evidence. Excerpts within a technique are ranked by
lexical relevance, then offset/ID. Selection takes one excerpt from each ranked
technique before returning to that technique for a second excerpt. This helps
source coverage but can include less relevant techniques when the match is weak.
Neither query text nor source text is executed as Cypher.

Explicit-ID scores remain 1.0 and exact-name scores 0.8. Lexical scores are mapped
below 0.75 using `0.75 * bm25 / (1 + bm25)`. These are ranking priorities, not
confidence or answerability probabilities. Diversity selection means output
scores need not decrease monotonically. Hybrid still fuses evidence ranks rather
than averaging branch scores.

## Important limits

A common word shared with an unrelated query may retrieve irrelevant context.
Only zero lexical overlap (with no name/ID match) guarantees empty graph results.
There is no newly calibrated abstention policy. The previous test query "unknown
unrelated question" overlaps source text and is no longer a valid zero-overlap
test; regression tests separately cover zero overlap and incidental overlap.

This is lexical graph anchoring followed by real chunk-edge traversal, not
semantic or arbitrary multi-hop reasoning. The preview still has no incident
links, malware relationships or inventory-to-vulnerability inference. Matching
does not establish that an alert is malicious or that retrieved evidence answers
the analyst's question.

## Reproduce

With the existing official stores prepared and database services running:

```powershell
$env:RETRIEVAL_CORPUS = 'official_attack20_1_preview'
$env:HF_HUB_OFFLINE = '1'
python -m rag.cli query 'Repeated failed authentication and password guessing' --mode graph --include-provenance
python -m evaluation.official_preview --output .cache/official_graph_matching.json
$env:RETRIEVAL_CORPUS = 'development'
```

The comparison now records `graph_matching_version` and also runs the two
existing unanswerable development challenge cases for each mode. Nonempty
retrieval on those cases is reported separately, not mixed into positive-only
Recall@3/MRR@3. Outages still abort rather than becoming misses. This is not a
held-out experiment, statistical significance test or model-answer evaluation.

The first preview report is retained at
`evaluation/results/official_preview_development.json`; the new recorded run is
`evaluation/results/official_graph_lexical_development.json`. Do not overwrite
the old report or claim that improved development recall alone proves overall
quality. Review both relevance and unanswerable behavior before adopting it.

## Recorded development results

| Mode | Recall@3 | MRR@3 | Nonempty context on unanswerable cases |
| --- | --- | --- | --- |
| No-RAG | 0.0000 | 0.0000 | 0/2 |
| Vector | 0.9167 | 0.6806 | 2/2 |
| Graph | 0.8750 | 0.7361 | 0/2 |
| Hybrid | 0.9583 | 0.7222 | 2/2 |

Compared with the preserved exact-only preview, graph Recall@3 increased from
0 to 0.875 and hybrid from 0.9167 to 0.9583 on these same 12 development cases.
This is a development improvement, not evidence of generalization or statistical
significance. No relevance labels or source records were changed to obtain it.
Zero graph context on these two negative cases does not establish a reliable
abstention policy; incidental-word overlap is demonstrated separately in tests.
Vector/hybrid still returned context for both negatives. No threshold was fitted
or enabled, and no model answer or response action was generated.

All 48 positive-case and eight negative-case service calls completed. The real
JSON graph tool smoke returned three distinct source IDs with pending-review
provenance for a natural-language query. **239 tests passed**, including live
graph and cached embedding checks. Shared JSON schemas remained unchanged.
