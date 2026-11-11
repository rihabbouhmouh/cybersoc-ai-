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

The committed `tool_latency_<mode>_smoke.json` files record two-round, three-case
local smoke runs (six measured calls per mode).

| Mode | Successful measured calls | p50 | p95 |
| --- | --- | --- | --- |
| No-RAG | 6/6 | 1445.89 ms | 1691.22 ms |
| Graph-RAG | 6/6 | 3453.15 ms | 3707.75 ms |
| Vector-RAG | 6/6 | 9957.54 ms | 10092.35 ms |
| Hybrid-RAG | 6/6 | 12067.00 ms | 12559.10 ms |

These calls all succeeded, including each separately recorded first call. Runs
were sequential on the local Windows development machine, not simultaneous or
controlled hardware experiments. The offline checkpoint passed 154 tests, with
three optional integration tests skipped; the graph smoke separately exercised
the live database through the tool boundary. Schema regeneration produced no
contract changes.

The completed four-mode reports contain no failed calls. Earlier Hybrid-RAG
attempts were interrupted after local subprocess stalls and produced no reports;
the saved hybrid run is the completed retry outside the sandbox. A separate
direct hybrid diagnostic returned three evidence items in about 11.48 seconds.
These collection differences prevent a controlled speed-ranking claim. The
completed comparison is saved as `tool_latency_comparison_smoke.json`.

Use the larger commands above for repeatable development comparisons; independent
evaluation and production latency objectives still require team review.

## Comparing recorded runs safely

After all four smoke reports exist in the same directory:

```powershell
python -m evaluation.tool_latency_comparison --directory evaluation/results --output .cache/tool_latency_comparison.json
```

The expected filenames are `tool_latency_<mode>_smoke.json`, where mode is
`no_rag`, `vector`, `graph` or `hybrid`. For custom runs, supply the same filenames
in a separate directory. This command reads reports only; it does not call tools,
start services or download models. Review output timestamps when a command fails,
because an older output file may remain.

It recomputes every summary from samples and rejects missing/duplicate/reordered
samples, negative or non-finite timings, inconsistent outcomes and mixed run
settings. Dataset, manifest, Python/OS, case order, rounds, top_k and deadlines
must match across modes; vector and hybrid must share the embedding lock.
Input-file hashes identify the exact reports compared. Failure counts and first
calls remain visible; it makes no fastest-mode recommendation.

These checks establish report consistency, not authenticity or experimental
control. The four smoke runs were collected at different times, with other local
development activity during collection. Matching Python/OS does not prove equal
dependency versions, hardware load or cache state. Use an otherwise idle machine
and larger, repeated, alternated-mode runs for performance conclusions.
