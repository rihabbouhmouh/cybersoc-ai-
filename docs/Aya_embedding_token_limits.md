# Embedding input token guards

Branch `feature/aya-retrieval-token-guards` follows
`feature/aya-malware-aware-retrieval`. This independent safety checkpoint prevents
silent truncation in the pinned embedding path. Default corpus selection,
retrieval request/result schemas and error codes remain unchanged.

## Why a character limit is insufficient

RetrievalRequest accepts up to 8,000 characters, but the pinned BGE tokenizer has
a 512-token input limit, including special tokens. A legal request can exceed
that token limit. FastEmbed's tokenizer normally truncates over-limit inputs;
the resulting vector can therefore omit query details without informing the
caller. Document embeddings can lose source text in the same way.

`rag.token_guard.TokenGuard` clones the verified runtime tokenizer and disables
truncation/padding on the clone only. It counts all input tokens including
special tokens against the runtime's configured limit. The model tokenizer
retains its normal batch/padding configuration. Queries and whole document
batches are validated before inference starts; no partial batch is embedded
when a later input exceeds the limit. No automatic shortening or truncation is
performed by the guard.

The shared `Embedder` applies this check to both query and passage embedding.
It protects development and official vector retrieval, their hybrid branches,
and ingestion paths that use that wrapper. The existing official preflight also
checks token fit before its optional direct model call. Direct use of the model
outside these paths must enforce its own input policy.

## Caller behavior

An over-limit or blank embedding input raises ValueError. The existing JSON
worker returns sanitized `RETRIEVAL_VALIDATION_FAILED` with retryable=false,
preserving request/correlation identity and omitting query text. Callers should
shorten the query, extract the relevant entities, or choose reviewed chunking
before retrying. Ingestion callers should chunk the source while preserving its
provenance. Changing a private input must not silently change an approved corpus.

The 8,000-character request contract remains unchanged because No-RAG and graph
retrieval do not require embedding inference. This guard does not set the SLM's
context budget, shorten a full incident automatically, choose evidence for an
agent prompt or establish an abstention policy. Those require separate workflow
and model-serving integration. Both hybrid branches remain required: input
failure does not trigger an unreported graph-only fallback.

## Verification

```powershell
$env:CYBERSOC_EMBEDDING_INTEGRATION = '1'
python -m pytest -q tests/test_token_guard.py
python -m evaluation.token_guard_checks --output .cache/token_guard_checks.json
```

The second command needs the existing prepared local Qdrant collections and
pinned cached model. It checks over-limit vector/hybrid requests and normal
retrieval for both development and official profiles. It temporarily changes
profile selection within its own process, then restores that process's previous
value; it does not edit `.env`. Use a new output path for each run.

Boundary tests with the real pinned tokenizer verify that 510 `hello` tokens
plus two special tokens fit and 511 plus the special tokens are rejected. They
also verify that a mixed valid/over-limit document batch fails before inference
and that runtime tokenizer settings are unchanged. Unit tests use synthetic
tokenizers and need no optional model dependencies or running databases.

This is a truncation-prevention/integration check, not an accuracy, latency or
security-detection benchmark. Matching input limits cannot establish that a
query is answerable, non-malicious or authorized to access an incident.

Recorded validation: **264 tests passed**, including live graph and cached
embedding checks. All six real JSON tool checks passed: over-limit vector and
hybrid calls were rejected in both profiles, while ordinary vector queries
returned T1110. The sanitized record is
`evaluation/results/token_guard_tool_checks.json`. Schema regeneration produced
no differences and the private `.env` remained unchanged. Student 2 should
handle the existing validation error by shortening/extracting the retrieval
query rather than retrying the same over-limit input indefinitely.
