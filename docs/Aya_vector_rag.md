# Vector-RAG baseline

Implementation: `rag/vector.py`. Stable entry point: `rag.service.retrieve`.
Local commands: `rag/cli.py`. This implements the retrieval part of RAG, not
answer generation. Evidence remains untrusted data for the agent/model consumer.

## Run from the repository root

Keep Qdrant running. The embedding model runs on CPU; an Ollama/SLM server is
not required. Install the optional vector dependencies:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-vector.txt
.\.venv\Scripts\python.exe -m rag.model_lock download
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m rag.cli ingest
.\.venv\Scripts\python.exe -m rag.cli query "Repeated failed authentication and password guessing" --top-k 3
.\.venv\Scripts\python.exe -m rag.cli evaluate
```

The explicit model-lock download prepares `.cache/embeddings` before ingestion.
It needs network access on a fresh machine and can take time. Runtime ingestion/
search now verify pinned local files and never auto-download them.
Never disable TLS verification to download them.
For network/certificate troubleshooting, see the environment guide.

On this machine the model download succeeded using the local public CA bundle:

```powershell
$env:REQUESTS_CA_BUNDLE = Join-Path (Get-Location) '.cache\windows-ca.pem'
.\.venv\Scripts\python.exe -m rag.model_lock download
```

After the model is cached, use offline model loading to avoid repeated metadata
requests (Qdrant still runs normally over localhost):

```powershell
$env:HF_HUB_OFFLINE = '1'
.\.venv\Scripts\python.exe -m rag.cli query "Repeated failed authentication and password guessing" --top-k 3
.\.venv\Scripts\python.exe -m rag.cli evaluate
```

These environment variables apply to the current terminal. To enable future
model downloads again, run `Remove-Item Env:HF_HUB_OFFLINE`.

## Original three-document smoke results (before expansion)

- 14 tests passed, including local Qdrant round-trip and failure cases.
- FastEmbed dependencies installed; `pip check` reported no broken requirements.
- Real model ingestion into the running Qdrant service upserted 3 documents.
- A second ingestion left the collection at exactly 3 points.
- Real password-guessing search returned T1110 first.
- The three development cases returned the expected technique first: Recall@1
  1.0, Recall@3 1.0 and MRR 1.0. End-to-end query times were approximately
  5047, 4196 and 4159 ms on this run (first includes model initialization).
  These are smoke results on the same tiny fixture used for development, not
  a held-out benchmark or evidence-faithfulness evaluation.

The corpus now contains nine summaries. Expected ingestion output: `"upserted": 9`.
Repeating ingestion updates the same stable UUIDs. It does not delete points or recreate an existing collection.
An incompatible vector dimension/distance raises an error. Query returns the
existing RetrievalResult JSON with `result.evidence`; inspect `source_ref` for
the expected MITRE ID, for example T1110 for password guessing. Ranking must be
verified with real embeddings; unit tests use deterministic fake vectors.

`evaluate` now loads 12 labeled cases from `datasets/retrieval_development.json`.
It reports source-level Recall@k, MRR@k and latency p50/p95. Warmup is timed
separately from the measured cases. No evidence-faithfulness metric is claimed.
See [evaluation protocol and push checkpoint](Aya_retrieval_evaluation.md).

## What gets stored

Collection: `soc_seed_bge_small_v1` by default, overridden only by
`QDRANT_VECTOR_COLLECTION`. The existing `QDRANT_COLLECTION` is not changed or
used by this adapter. Restart the Python process after environment changes.

- Embeddings: FastEmbed 0.4.2, `BAAI/bge-small-en-v1.5`, 384 dimensions, cosine.
- Payload: MITRE ID/URL, authored summary, review date, text SHA-256, embedding
  model, index version and ingestion timestamp. These are internal Qdrant fields;
  they do not add fields to the shared retrieval response.
- Evidence score: `(cosine_similarity + 1) / 2`, bounded to [0, 1]. This is a
  ranking score, not confidence that an incident or source statement is true.
- Nine summaries in `datasets/knowledge_seed.json` are project-authored,
  source-checked development fixtures, not verbatim MITRE content or a full corpus.
  MITRE sources: https://attack.mitre.org/techniques/T1110/,
  https://attack.mitre.org/techniques/T1566/,
  https://attack.mitre.org/techniques/T1078/.

## Safety and limitations

The CLI only ingests the bundled fixture. Before changing it, review its text and
source links. Ingestion checks schema, size, duplicate IDs, and exact MITRE URLs;
it does not fetch URLs. A URL allowlist or a content hash cannot prove content is
safe. There is no general-purpose external-document ingestion yet. SHA-256
detects accidental content changes, not a malicious database administrator who
can replace both the content and its hash.

Search filters to this adapter's index version. Database/network operations use
the configured timeout and failures propagate explicitly. Model downloads and
embedding computation do not yet have a cancellable total deadline. Agent owners
must isolate/blocking work and enforce workflow deadlines before integration.
There is no tenant separation; use only public development knowledge here.

The existing model revision, artifact checksums and CPU runtime versions are now
pinned; see [embedding lock setup](Aya_embedding_lock.md). Student 5 must still
review the baseline before final experiments.
Graph and Hybrid modes now have separate guides; external threat-intelligence
enrichment remains unfinished. See [Graph-RAG](Aya_graph_rag.md) and
[Hybrid-RAG](Aya_hybrid_rag.md).

## Team notification

> Student 3 added local Vector-RAG ingestion/search and CLI smoke evaluation.
> Existing HTTP APIs and retrieval request/result schemas are unchanged. Internal
> Qdrant payloads now include provenance and index metadata. The provisional
> embedding baseline is BGE-small-en-v1.5 (384 dimensions) via FastEmbed 0.4.2 in
> a separate collection. Student 5: review/freeze model artifacts before final
> experiments. Student 2: vector mode now calls real retrieval and propagates
> dependency failures; No-RAG remains database-free. No workflow or response
> action execution was added.

FastEmbed reference: https://qdrant.tech/documentation/fastembed/fastembed-quickstart/.
