
# Official MITRE ATT&CK source import

This checkpoint adds a reproducible official-source extraction path, separate
from the existing nine project-authored summaries. Source:
[MITRE's attack-stix-data repository](https://github.com/mitre-attack/attack-stix-data),
Enterprise ATT&CK 20.1, pinned to commit
`a8db2f52eb933c9c99060c123e088b3326d3a607`.
The source lock records exact file sizes and SHA-256 hashes for the STIX bundle
and the repository license at that commit.

## What is imported

`datasets/attack_source_lock.json` selects the same nine parent technique IDs as
the development corpus. `rag.attack_import` extracts their complete, unchanged
STIX 2.1 attack-pattern objects into a review snapshot. Original names,
descriptions, external references, dates and other source properties are retained.
It rejects revoked/deprecated selections, missing records, duplicate object IDs,
duplicate JSON keys, mismatched technique URLs and source hash/size mismatches.
The exact license text and its source hash accompany the snapshot.

This is a bounded technique subset, not the full ATT&CK knowledge graph. Malware,
groups, mitigations, STIX relationship objects, sub-techniques, CVE/CWE and NVD
records are outside this import. References inside source descriptions remain
untrusted data; the importer never follows their URLs or executes their content.
Source pinning detects changes relative to the checked-in lock; it is not proof
of independent review or resistance to an attacker who can edit the lock too.

## Reproduce locally

The explicit fetch command is the only network operation. It accepts no URL
argument, sends no incident data, disables redirects and environment proxies,
verifies TLS, bounds download size and checks every downloaded byte against the
lock. Existing cached files are verified rather than overwritten.

```powershell
python -m rag.attack_import fetch
python -m rag.attack_import prepare --bundle .cache/attack_source/enterprise-attack.json --license .cache/attack_source/LICENSE.txt --output .cache/attack_review_snapshot.json
```

`prepare` is offline and refuses to overwrite an existing output file. Use a new
output path when repeating it. It writes a snapshot with `review_status: pending`,
`approval_granted: false` and `active_corpus_changed: false`. Neither command is
exposed as an agent tool. The full source bundle stays under ignored `.cache/`.
The small extracted snapshot is committed for review with its attribution.
It is stored in `datasets/attack_official_subset.json`. The lock fingerprint in
the snapshot hashes canonical JSON, avoiding differences from Git line endings.

Local verification extracted all nine selected records from the 55,277,605-byte
bundle and preserved their original descriptions and license text. The source
bundle SHA-256 is
`539a843a7b53ed9749740b2123dddae3726b1a4831841c32aca740b011b910b5`.

## Runtime adoption is a separate migration

### Deterministic chunks

`rag.attack_chunks` now prepares `datasets/attack_official_chunks.json` from the
pinned subset. The nine techniques yield 23 chunks using 800-character windows
with a 100-character overlap. Offsets refer to the original technique name,
two newlines, then its complete original description. No Markdown stripping,
summary rewriting or silent text truncation is performed. Character windows may
split words, links or sentences; this baseline is deterministic, not a semantic
chunker. Character length is not a token guarantee; validate tokenizer lengths
before indexing with a chosen embedder.

Each chunk carries its parent technique/source URL, STIX identity and modified
time, character offsets, original-object hash, full-text hash and chunk-text
hash. UUID5 identities bind source commit, object hash, offsets and chunking
configuration. The package preserves the source license and remains review
pending. `datasets/attack_snapshot_manifest.json` pins the canonical subset;
it is a consistency baseline, not a signed approval or independent review.

```powershell
python -m rag.attack_chunks --output .cache/attack_chunks_check.json
```

The command is offline, takes no external URL, refuses an existing output path,
and never writes a database. Tests reconstruct all original text from overlapping
chunks, verify hashes and stable IDs, and reject tampering. The committed chunk
package is staging data, not an accepted KnowledgeDocument or retrieval response.
Its `official_attack_excerpt` content kind is internal preparation metadata;
it has **not** been added to the shared evidence-provenance contract.

### Token preflight and Qdrant staging

`rag.attack_embedding_check` regenerates and verifies the chunk package, verifies
the pinned embedding artifacts/runtime, loads FastEmbed's tokenizer configuration,
and disables truncation/padding before counting input tokens including special
tokens. This avoids mistaking a silently truncated input for one that fits.

```powershell
python -m rag.attack_embedding_check --embed --output .cache/attack_embedding_check.json
python -m rag.attack_index ingest
python -m rag.attack_index verify
```

The optional `--embed` step computes every passage vector locally and checks
count, dimensions, finite values and nonzero content. The recorded development
preflight (`evaluation/results/attack_embedding_preflight.json`) found all 23
chunks fit, with a maximum of 233 tokens against the pinned 512-token limit;
all 23 vectors passed the checks. The current pinned passage path adds no prefix.
Changing model, tokenizer, formatting or prefixes requires repeating this check.

The operator-only index command checks token fit before creating the fixed
`soc_attack20_1_bge_chunks_v1` collection. It preserves the baseline collection,
stores source/chunk/embedding-lock metadata, then verifies exact payloads, point
count and vector validity. An existing staging collection must already match;
it is never silently overwritten, deleted or repaired. A failed write can leave
an incomplete collection requiring operator investigation. Verification checks
vector dimensions/finite/nonzero values; it does not independently recompute each
stored vector to prove its semantic correctness.

Local ingestion and repeat verification succeeded with 23 points. Qdrant must be
running and the pinned model cached; these operator checks are not enabled in
offline CI. The index is staging only: do not point `QDRANT_VECTOR_COLLECTION`
at it yet, because the current runtime expects the old summary/index format.
Neither these commands nor the new staging records are exposed to agents.

### Pending graph staging and runtime switch-over

Official records now also have an isolated Neo4j staging namespace:
`student3_attack20_1_stage_v1`. It contains 9 `AttackTechnique` nodes,
23 `AttackChunk` nodes and one `AttackSnapshot` metadata node, with 23
`HAS_CHUNK` relationships. These are source/chunk associations; no official
malware relationships or real incident associations are inferred.

```powershell
python -m knowledge_graph.official_stage ingest
python -m knowledge_graph.official_stage verify
```

Commands regenerate/verify the pinned chunk package, use fixed parameterized
Cypher and preserve the existing demo graph. Data writes use one transaction;
schema constraints may persist after a failed data transaction. Repeat ingestion
verifies existing contents rather than overwriting them. Unexpected nodes, text,
metadata or relationships cause rejection with no automatic repair. Namespace
separation is logical, not authorization. New staging labels and constraints
need team review before consumers adopt them.

Local ingestion and repeated verification succeeded: **33 nodes and 23 edges**.
The staging graph is not selected by existing graph/hybrid retrieval, whose
legacy summary/provenance handling is still unchanged.

Follow-up: an explicitly selected official retrieval preview is now available;
see [preview and contract notice](Aya_official_retrieval_preview.md). The preceding
staging notes describe the baseline configuration, which remains the default.

The current KnowledgeDocument and provenance contracts explicitly describe
project-authored summaries and enforce a short text limit. We must not relabel
official descriptions as project-authored summaries or silently truncate them.
The existing runtime, baseline Qdrant collection, graph namespace, corpus manifest and
recorded baseline results therefore remain unchanged. The new Qdrant staging
collection is separate and is not automatically selected.

Next, review a proposed official-content representation and deterministic chunking
with source IDs/chunk hashes. Update ingestion and provenance validation together,
use a new versioned Qdrant collection and graph namespace, and rerun comparison
and negative-case checks before switching runtime configuration. Preserve the old
baseline for reproducibility. Team notification is required for any proposed
contract/content-kind additions; no such shared payload changes are made here.

The official source records can be inspected now. Independent content/license
review remains pending and no CLI grants approval automatically. This extraction
does not establish that a real host has any vulnerability or suffered an attack.
