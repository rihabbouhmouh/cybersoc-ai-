# Bounded official CWE knowledge import

Branch `feature/aya-official-cwe-import` follows
`feature/aya-retrieval-token-guards`. This independent knowledge checkpoint adds
six official weaknesses and their source-declared in-subset parent relationships.
Default retrieval, shared HTTP/JSON contracts, CVE enrichment and private `.env`
are unchanged. The new graph schema is staging data for team review.

## Source and version

The official [CWE REST API documentation](https://github.com/CWE-CAPEC/REST-API-wg/blob/main/Quick%20Start.md)
describes the version and weakness endpoints. The captured API reported content
version **4.21**, content date **2026-10-28**. Capture date: **2026-11-14**. Its
version response was checked before/after downloading. This is the observed API
version, not a claim that it is the latest published CWE release.

Selection: CWE-20, 74, 78, 79, 89 and 502. These are bounded input-validation,
injection and deserialization knowledge examples, not a complete CWE import or
representative evaluation set. No mapping to the project's CVE summaries is
invented from names or descriptions.

Files:

- `datasets/cwe_source_lock.json`: fixed official URLs, sizes and raw-byte hashes.
- `datasets/cwe_official_subset.json`: complete original weakness records, API
  version response, and the captured terms-of-use HTML with its source hash.
- `datasets/cwe_snapshot_manifest.json`: canonical snapshot pin; review pending.

The [CWE terms-of-use page](https://cwe.mitre.org/about/termsofuse.html), including
copyright and license text, accompanies the snapshot. Independent content/reuse
review is still pending. Example code, descriptions, URLs and HTML inside source
records remain untrusted data; none is rendered as executable content or fetched
as a reference. Pins are consistency controls, not signatures or approval.

## Reproduce and inspect

```powershell
python -m threat_intel.cwe_import fetch
python -m threat_intel.cwe_import prepare --output .cache/cwe_subset_check.json
python -m threat_intel.cwe_import lookup --source-ref CWE-89
python -m knowledge_graph.cwe_stage ingest
python -m knowledge_graph.cwe_stage verify
```

Only explicit `fetch` uses the network, and only for the eight locked URLs.
It verifies TLS, rejects redirects/compressed responses, bounds file size and
checks hashes before writing. Existing cache files are verified, not silently
repaired. Prepare is offline, validates each expected weakness identity/status
and refuses an existing output path. Lookup uses the pinned local snapshot.

API endpoints are mutable. If remote bytes change, fetch fails instead of
upgrading the dataset silently. Preserve the verified `.cache/cwe_source` files
in an appropriate source archive for raw-byte reproduction. The committed
snapshot remains available offline, but it cannot recreate the exact formatting
of a changed historical API response. A future source refresh needs a new review,
lock and versioned graph namespace.

## Graph contents

Namespace `student3_cwe4_21_stage_v1` has six `CWEWeakness` nodes, one metadata
node and four `CHILD_OF` relationships. Only RelatedWeaknesses entries whose
Nature is ChildOf and whose parent is in the imported subset become edges.
View/ordinal details are preserved in source JSON and hashes; this is not an
inferred hierarchy. Other relationships remain in the original record data.

```cypher
MATCH p=(c:CWEWeakness {namespace: 'student3_cwe4_21_stage_v1'})
  -[:CHILD_OF]->(parent:CWEWeakness)
RETURN p LIMIT 50;
```

Ingestion uses fixed parameterized queries and one data transaction. Existing
contents must verify exactly; no overwrite/delete/repair is performed. Schema
constraints may remain after a failed data transaction. Logical namespaces are
not access control. An unknown or unselected CWE has no implication about real
software or a host's security.

## Remaining adoption work

Source statuses are retained: CWE-74 is Incomplete and CWE-502 is Draft in this
capture. Review abstraction and mapping guidance before any real CVE-to-CWE
classification. CWE describes weakness types; a CVE identifies a vulnerability
record. This import does not establish affected versions, exploitability, CVSS,
host vulnerabilities, mitigation effectiveness or MITRE ATT&CK mappings.

Student 1 should review the new staging labels/constraints. Runtime CWE retrieval,
source-supported CVE/CWE linking and any agent/API contract additions need a
separate reviewed integration. The existing MITRE-only KnowledgeDocument format
is not reused or relabeled to accommodate CWE records. NVD is not imported by
this checkpoint, and NVD specifically is not a mandatory source in the brief.

Validation: **270 tests passed**, including live graph and cached embedding
checks. Repeat CWE ingestion verified seven nodes and four source-supported
edges; corrupted cache/snapshot data is rejected. All eight pinned cache files
verified offline and existing shared JSON schemas regenerated without changes.
The sanitized graph report is `evaluation/results/cwe_graph_smoke.json`.
