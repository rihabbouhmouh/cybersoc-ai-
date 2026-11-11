# Pinned embedding artifact/runtime baseline

This checkpoint freezes the existing embedding baseline, not a new model choice.
It adds no shared JSON fields, HTTP routes, corpus changes or graph migration.
Source/evidence IDs and ranking rules are unchanged. Student 5 should still review
the model choice and artifact provenance before the final study.

## Verify this machine

```powershell
.\.venv\Scripts\python.exe -m rag.model_lock verify
```

Expected: verified=true, file_count=5, revision
aa8f8b060edb00e03bfdd08813a2949946c8ba55 and a lock_sha256 value. This command is
offline: it checks files and package versions, without approving or downloading
anything. Runtime vector/hybrid construction performs these checks before loading.
No-RAG, graph-only and CVE enrichment do not require embedding files.

The lock in datasets/embedding_model_lock.json records:

- BAAI/bge-small-en-v1.5 and its qdrant/bge-small-en-v1.5-onnx-q artifact repository.
- The immutable 40-character revision already present in the development cache.
- SHA-256 and exact size of the ONNX model and four tokenizer/config files.
- 384 output dimensions and the observed FastEmbed/ONNX Runtime/tokenizer/Hub/
  NumPy package versions, also pinned in requirements-vector.txt.

The lock pins the observed previously downloaded baseline. It is not a signed
release attestation, proof of model quality, security audit or independent approval.
Changes to both files and lock require trusted repository review. The project
model/package choice still needs Students 1/5's operational and research review.

## First setup or repair on another machine

Install Python 3.11 and the isolated vector requirements, then explicitly fetch
the pinned files before ingestion:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-vector.txt
.\.venv\Scripts\python.exe -m rag.model_lock download
.\.venv\Scripts\python.exe -m rag.model_lock verify
.\.venv\Scripts\python.exe -m rag.cli ingest
```

If HF_HUB_OFFLINE is set and files are missing, remove that flag before the
explicit download with `Remove-Item Env:HF_HUB_OFFLINE`. Network/TLS trust must
be configured normally; never disable certificate verification. Existing local
certificate troubleshooting notes remain applicable. No Hugging Face token is
sent by this public download command (token=False).

Download requests a fixed repository, exact revision and five known file names
from the official Hub endpoint. Runtime loading never downloads, follows main,
falls back to another artifact source or accepts a model-selected path/repository.
It rejects missing/changed/extra files. Normal Hugging Face symlinks into the same
cache blob store are supported; artifacts resolving outside that cache are refused.

For a corrupt cached file, stop retrieval and investigate. An explicit repair is:

```powershell
.\.venv\Scripts\python.exe -m rag.model_lock download --force
```

This redownloads the same pinned revision and rechecks it. Do not change the
expected hash simply to make verification pass. Network download time is not
bounded by the retrieval worker's deadline because downloads are operator-only.

## Existing local index: one-time metadata refresh

The baseline's bytes did not change. A parity check found zero vector difference
for one query and all nine documents under the same local CPU runtime; the raw
smoke report is evaluation/results/embedding_integrity_check.json. This is not
a guarantee of bitwise identity across architectures, OSes or native libraries.

Run rag.cli ingest once after pulling to add embedding_lock_sha256 to internal
Qdrant payloads. Old/missing pin metadata deliberately fails retrieval until
refreshed. Your development index was already refreshed during implementation.
No collection deletion, graph-init or schema change is needed for this checkpoint.
The existing source provenance object continues to describe the corpus/manifest;
the model lock digest is recorded separately in internal index/evaluation metadata.

A long-running embedder retains its loaded lock digest. Changing the lock file
requires restarting the process; it cannot silently use old in-memory weights with
a new lock. Future experiment reports include the lock digest where applicable.
Earlier reports are historical and must not be retroactively described as pinned
model experiments just because the artifacts match today's observed baseline.

## Loader implementation and limits

FastEmbed 0.4.2 does not expose the newer direct-model-path interface in this
installed version. rag/pinned_embedding.py uses local subclasses of TextEmbedding
and OnnxTextEmbedding to override artifact resolution with the verified path. It
does not mutate the library's global registry. Exact package version checks guard
this version-specific adapter. CPUExecutionProvider and two threads are explicit.
Parallel embedding workers are disabled so they cannot invoke an unpinned loader.

The files are checked before loading, not continuously attested while the model
runs. Cache/lock/package ownership and OS/database controls are still required.
The five package pins are not a complete transitive wheel/container lock, and
package code itself is not authenticated by these file hashes. This preserves an
experiment baseline; it is not a recommendation to deploy old packages without
security review. Other team modules may need separate environments/containers.

To change models/runtime deliberately: review the new artifact source/license and
runtime versions, update the lock and adapter/tests, version the index/collection,
restart serving and rebuild embeddings. A different model can invalidate ranking
comparisons even if dimensions stay the same. Do not mix embedding spaces in one
active collection or silently update a published experimental baseline.
Evidence IDs currently incorporate INDEX_VERSION; if a future upgrade changes
that version, include graph evidence-ID refresh/validation in the migration plan.
This checkpoint leaves INDEX_VERSION unchanged, so graph IDs do not change.

## Tests and push checkpoint

```powershell
$env:CYBERSOC_EMBEDDING_INTEGRATION = '1'
$env:CYBERSOC_GRAPH_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Tests cover same-size tampering, missing/extra files, path traversal/unpinned
revision rejection, runtime version mismatch, stale index metadata and long-lived
embedder/lock mismatch. The opt-in cached-model test makes downloader paths fail
if invoked, then verifies local embedding still works.

Verified for this checkpoint: 116 tests passed with live Neo4j and cached-model
integration enabled. The smoke comparison found max absolute difference 0.0 for
one query and all nine corpus document vectors under the same local runtime. The
local vector index was refreshed and filtered Hybrid-RAG returned T1110 with
provenance. All five local artifact checks passed after loading as well.

Team note:

> Student 3 pinned the existing embedding revision, artifact hashes and CPU runtime
> package versions. Retrieval/TI success and error schemas are unchanged. Pulling
> now requires the pinned vector dependencies/files and a one-time rag.cli ingest
> refresh for internal index metadata. Runtime will not auto-download or accept a
> changed artifact. Please review docs/Aya_embedding_lock.md before model upgrades.

Suggested commit: `Pin embedding artifacts and enforce runtime integrity checks`.
Commit the small lock JSON and verification report, never the model files, cache
or credentials. No commits/pushes are performed automatically.

References: [FastEmbed 0.4.2 loader source](https://github.com/qdrant/fastembed/blob/v0.4.2/fastembed/text/onnx_embedding.py),
[Hub revision-based downloads](https://huggingface.co/docs/huggingface_hub/main/en/package_reference/file_download).
