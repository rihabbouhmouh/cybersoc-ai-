# Repeated retrieval tool timing

The original retrieval evaluation times direct service calls once per case.
`evaluation.tool_latency` instead measures the real JSON tool boundary used by
agent consumers, including process startup and validation. It does not change
the retrieval contracts or install a new runtime timeout policy.

From the repository root with the virtual environment active:

```powershell
python -m evaluation.tool_latency --mode no_rag --rounds 3 --cases 12 --output .cache/latency_no_rag.json
python -m evaluation.tool_latency --mode vector --rounds 3 --cases 12 --output .cache/latency_vector.json
python -m evaluation.tool_latency --mode graph --rounds 3 --cases 12 --output .cache/latency_graph.json
python -m evaluation.tool_latency --mode hybrid --rounds 3 --cases 12 --output .cache/latency_hybrid.json
```

No-RAG needs no running database or downloaded embedding model. Vector and hybrid
need the verified cached embedding artifacts and populated Qdrant; graph and
hybrid need the initialized Neo4j namespace. Follow the existing setup guides.
Allow several minutes for the full comparison. Each command measures one mode;
mode order and machine load may influence results. Keep configuration, case
count, rounds, top_k, dependency versions and machine conditions consistent when
comparing runs, and record the environment separately for a final experiment.

The first call is reported separately. Every call starts a fresh worker, so
subsequent calls may benefit from filesystem/database caches but do not reuse an
in-memory embedding model. The remaining samples report p50/p95 using linear
interpolation, separately for all outcomes and successful calls. Failed calls
retain their error codes and elapsed times; no successful latency is reported
when all measured calls fail. Any tool failure, including the first call, makes
the command exit with status 1 after writing the diagnostic report. Unexpected
runner or validation errors produce no new report; an older output file may
still exist and must not be mistaken for a new successful run.

Reports record dataset/manifest/model-lock fingerprints, Python/OS, case IDs,
rounds and deadline. They omit queries, evidence text, credentials and raw
request identifiers. Stored reports are local development measurements, not
capacity claims. These sequential small-sample runs measure neither concurrency,
LLM TTFT/tokens-per-second, answer faithfulness nor end-to-end SOC performance.

The committed `tool_latency_no_rag_smoke.json` and `tool_latency_graph_smoke.json`
record two-round, three-case local smoke runs (six measured calls per mode).

| Mode | Successful measured calls | p50 | p95 |
| --- | --- | --- | --- |
| No-RAG | 6/6 | 1445.89 ms | 1691.22 ms |
| Graph-RAG | 6/6 | 3453.15 ms | 3707.75 ms |

These calls all succeeded, including each separately recorded first call. Runs
were sequential on the local Windows development machine, not simultaneous or
controlled hardware experiments. The offline checkpoint passed 154 tests, with
three optional integration tests skipped; the graph smoke separately exercised
the live database through the tool boundary. Schema regeneration produced no
contract changes.

Use the larger commands above for repeatable development comparisons; independent
evaluation and production latency objectives still require team review.
