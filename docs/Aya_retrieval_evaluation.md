# Retrieval development evaluation and checkpoint

The public retrieval contracts and HTTP routes are unchanged. The CLI's local
evaluation report format has changed; it is not a service-boundary payload.

## Dataset and source review

`datasets/knowledge_seed.json` contains nine short project-authored summaries.
Each has a MITRE technique URL and review date. The added sources are:

- https://attack.mitre.org/techniques/T1059/
- https://attack.mitre.org/techniques/T1486/
- https://attack.mitre.org/techniques/T1046/
- https://attack.mitre.org/techniques/T1053/
- https://attack.mitre.org/techniques/T1003/
- https://attack.mitre.org/techniques/T1021/

`datasets/retrieval_development.json` contains 12 separate incident-style query
fixtures with relevant source IDs. One case has two relevant sources. These were
authored for development with knowledge of the corpus; they are not independently
annotated, held-out data, real SOC logs or a complete ATT&CK benchmark. Ask Student
5 to review the labels and prepare a separate frozen test set. Do not tune on that
test set once frozen.

## Run

With Qdrant running and the embedding model already cached:

```powershell
$env:HF_HUB_OFFLINE = '1'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m rag.cli ingest
.\.venv\Scripts\python.exe -m rag.cli evaluate --mode no_rag --output evaluation/results/no_rag_development.json
.\.venv\Scripts\python.exe -m rag.cli evaluate --mode vector --output evaluation/results/vector_development.json
```

Ingest first so the database contains the current corpus. The ingestion remains
an upsert; it does not remove stale documents if you later shrink the corpus. Use
a new collection for a different frozen corpus or incompatible model. Do not
change shared collection contents casually.

Reports include dataset/corpus hashes, model/index IDs, package versions, Python
version, warmup time, per-case ranks, and aggregate metrics. They intentionally
contain only public synthetic query text, not private alerts or credentials.
Rerunning with `--output` overwrites that local report file; review its diff before
committing. Machine-specific latency variation is expected.

## Metrics

- Recall@k: fraction of labeled relevant sources present among the first k unique
  retrieved source IDs. This can be fractional when a case has multiple labels.
- MRR@k: mean reciprocal rank of the first relevant source within k, or zero
  when none appears. Multiple chunks of one source do not count twice.
- Latency: wall-clock retrieval time, with a separate startup/warmup request.
  Percentiles use linear interpolation over one measured pass of the 12 queries.
  This sample is too small for a performance conclusion or production SLO.
- No-RAG returns no retrieved evidence, so its retrieval recall/MRR are zero by
  design. That says nothing about an LLM's answer quality without retrieval.

Failures abort evaluation rather than quietly counting an outage as a retrieval
miss. Score values are ranking signals, not truth probabilities. Faithfulness,
negative/out-of-domain rejection, robustness to injection, and action correctness
require separate tests and are not measured here.

## Ready-to-push checkpoint

Measured development results (9 documents, 12 queries, k=3):

| Mode | Recall@3 | MRR@3 | Latency p50 | Latency p95 |
| --- | --- | --- | --- | --- |
| No-RAG | 0.0000 | 0.0000 | <1 ms | <1 ms |
| Vector | 0.9583 | 0.9444 | 4144.91 ms | 4161.99 ms |
| Graph | 1.0000 | 0.9583 | 12.29 ms | 22.33 ms |
| Hybrid | 1.0000 | 1.0000 | 4165.75 ms | 4255.21 ms |

The latest Hybrid-RAG checkpoint passed 35 tests. The first 11 vector queries ranked a labeled source first.
Case dev-12 (stolen credentials used over SSH) retrieved T1078 at rank 3 but
missed the other label T1021 in the top three. Its recall is 0.5 and reciprocal
rank is 1/3. This is a development failure to investigate, not a reason to remove
the case or change its label to match the model. No model tuning was performed
on these results. The raw reports preserve exact times and all per-case outputs.

Commit the Vector-RAG implementation together with the expanded fixtures,
evaluation runner/tests, documentation, and the two measured JSON reports. This
forms one coherent checkpoint before Graph-RAG work. Keep `.env`, `.venv`, model
cache, certificates, database volumes and Python/pytest caches out of Git.

Suggested message:

```text
Implement Vector-RAG baseline and development retrieval evaluation
```

Team note:

> Vector-RAG and a No-RAG/vector development comparison are ready. Existing API
> routes and retrieval payloads are unchanged. Nine MITRE-linked authored
> summaries and 12 labeled development queries are included. Student 5: please
> review the provisional embedding model and relevance labels before final
> experiments. Graph/Hybrid modes and external threat enrichment are still pending.
