# Ingestion review gate and index consistency

This checkpoint adds an internal trust manifest, not public API/payload fields.
Existing retrieval IDs, model, vector dimensions, graph node labels and scores
are unchanged. Existing local indexes need the non-destructive refresh below.

## Refresh and verify

```powershell
$env:HF_HUB_OFFLINE = '1'
.\.venv\Scripts\python.exe -m rag.review
.\.venv\Scripts\python.exe -m rag.cli ingest
.\.venv\Scripts\python.exe -m rag.cli graph-init
$env:CYBERSOC_GRAPH_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

The first command checks the current development corpus offline without touching
embeddings or databases. `accepted: true` means it matches the existing pinned
baseline. It does not approve a new source. No reset, deletion or collection
recreation is needed for this checkpoint. Only private local indexes are refreshed.

`rag.review path/to/candidate.json` checks a candidate against the same baseline.
It exits 1 on rejection, does not echo document contents or error snippets, and
does not write the candidate, edit the manifest, fetch URLs or ingest data.
Rejected input must stay outside the active corpus until reviewed. Automatic
quarantine storage/retention and general document import remain future work.

## What is pinned

`datasets/knowledge_manifest.json` records:

- The nine known development source IDs and canonical hashes of each full record.
- A canonical corpus hash and corpus_version.
- A canonical hash of the graph's reviewed terms and synthetic incident fixtures.
- A review scope of `development_source_checked`.

These are project-authored summaries already checked against source pages during
development. This scope does not assert independent student/professor approval.
The initial manifest pins that existing baseline; no new knowledge was added.
Canonical JSON hashing ignores indentation, line endings and dictionary key order.
Document-list hashing also sorts by source ID. Content, source metadata, missing
documents and changed fixture links still require review.

Both ingestion paths validate the corpus before embeddings or database writes.
Calling VectorStore.ingest directly also enforces the gate; bypassing load_seed
does not grant approval. No automatic "approve" command is exposed to a tool.

## Runtime checks

Vector retrieval verifies the reviewed document count, expected point IDs, source
records, content hashes, model/index IDs and manifest metadata. It revalidates
returned hits too. A forged text plus its newly recomputed stored hash is rejected
when it does not match the repository manifest. Extra/missing active-index points
or old metadata cause explicit failure rather than success with stale evidence.

Graph retrieval checks the manifest/corpus/fixture metadata marker and exact
Term -> Technique lookup pairs, then validates returned source records, hashes
and evidence IDs. It does not attest every incident node/relationship or verify
that every technique node remains present. Backend/database controls and broader
inventory attestation remain necessary.

These extra reads add latency. Earlier saved comparison reports predate this gate
and must not be presented as current guarded-retrieval latency measurements.
The evaluation runner records the review manifest in future reports. Ranking
formulas and relevance labels are unchanged.

## Updating knowledge safely

1. Keep candidate input outside the active corpus. Review its content and source
   provenance, including malicious instructions, unsupported claims and secrets.
2. Agree changes with the team, update the corpus, review manifest and affected
   tests in one reviewed PR. Hashes identify content; they do not establish truth.
3. Version the corpus and prepare an index migration. If a corpus shrinks, upsert
   alone cannot remove obsolete points/edges. Prefer a new collection/namespace.
4. Refresh approved vector data. A graph namespace already associated with another
   manifest is refused during graph-init, to avoid leaving old lookup edges behind.
   Configure a new server-owned NEO4J_RETRIEVAL_NAMESPACE (student3_* lowercase
   identifier) for a new reviewed graph, or use a separately reviewed migration.
5. Validate indexed data and rerun retrieval/security evaluation before adoption.

For this first upgrade only, legacy graph metadata can be refreshed in place if
its stored file hashes match the exact current reviewed baseline. A changed legacy
corpus/fixture is refused. Named constraints remain idempotent and no old graph
data is dropped.

## Threat-model limits

The manifest is not cryptographically signed. A malicious maintainer who can edit
both data and manifest can bypass this mechanism. Protect it through repository
review, ownership and deployment permissions; independent sign-off is pending.
No regex can guarantee absence of prompt injection. Retrieved evidence remains
untrusted data and cannot override agent instructions or authorize actions.

This gate does not attest embedding/model binaries, vectors, all graph incident
relationships, tenant access or source truth. It is not complete RAG-poisoning
protection. Immutable model artifacts, independent content review, private-input
redaction, resource limits and production audit workflows are still required.

## Team notification and commit

Verification for this checkpoint: 54 tests passed with live Neo4j integration.
The local nine-document vector corpus and demo/test graph namespaces were refreshed
successfully. A live hybrid call through the process tool returned T1110 first.
Tests cover altered text/metadata, missing documents, changed lookup links, stale
metadata, and text tampering accompanied by a recomputed stored content hash.

> Student 3 added a pinned development-corpus manifest and ingestion/runtime
> consistency checks. Public APIs and retrieval JSON are unchanged. After pulling,
> run rag.cli ingest and rag.cli graph-init once to refresh internal metadata;
> old metadata intentionally fails validation. Data/graph changes now require
> coordinated manifest review and a versioned index migration. This is a
> development trust gate, not independent approval or complete poisoning defense.

Suggested commit: `Guard ingestion with reviewed corpus manifest and stale-index checks`.
