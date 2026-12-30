# Official CVE records and provider-attributed CWE links

Branch `feature/aya-official-cve-cwe-links` follows `feature/aya-official-cwe-import`.
This checkpoint adds two complete official CVE records and a separate knowledge
graph. Existing enrichment responses, authored offline fixtures, retrieval
profiles, shared JSON/HTTP contracts and private `.env` remain unchanged.

## Source and bounded selection

Source: [CVEProject/cvelistV5](https://github.com/CVEProject/cvelistV5), commit
`3b7e8618cd94528ef41872f9539cad541980b08d`. Import only CVE-2021-44228 and
CVE-2023-34362, the same public IDs already used in the development enrichment
fixtures. These new records are official source data, not replacements for the
authored summaries and not an NVD import. Full CNA/ADP containers, affected data,
references, dates, metrics and source metadata are preserved without normalizing
them into host vulnerability findings.

`datasets/cve_source_lock.json` pins URLs, sizes and raw hashes for the two records,
repository README and captured [official static CVE terms](https://cveproject.github.io/docs/terms.html).
`datasets/cve_official_subset.json` preserves source records, terms and extracted
weakness assertions. `datasets/cve_snapshot_manifest.json` pins canonical snapshot
content and the exact imported CWE snapshot. Source content remains review pending.

## Mapping semantics

The [CVE JSON format](https://cveproject.github.io/cve-schema/schema/docs/) supports
structured `problemTypes.descriptions[].cweId` entries in CNA and ADP containers.
Extraction uses only those explicit IDs. It does not parse a CWE number from
prose, infer a mapping from a vulnerability name or merge different providers'
claims into a preferred answer. Every assertion retains provider metadata,
container path, exact JSON assertion path, source assertion and record hashes.

The captured records provide:

| CVE | Explicit CWE | Container | In current CWE subset |
| --- | --- | --- | --- |
| CVE-2021-44228 | CWE-502 | CNA | Yes |
| CVE-2021-44228 | CWE-400 | CNA | No |
| CVE-2021-44228 | CWE-20 | CNA | Yes |
| CVE-2023-34362 | CWE-89 | CISA-ADP | Yes |

MOVEit's CNA problem type is text-only `n/a`; its CWE-89 mapping here is explicitly
attributed to the CISA ADP container. CWE-400 is retained as a source assertion,
but no placeholder weakness node or guessed definition is created. Multiple
provider/language assertions can remain distinct edges; no provider consensus
or confidence claim is inferred. Rejected records produce no classification
links, and reserved/non-public states are refused. Validation gates the fields
needed for extraction; it is not a complete implementation of the CVE JSON schema.

## Commands

```powershell
python -m threat_intel.cve_import fetch
python -m threat_intel.cve_import prepare --output .cache/cve_subset_check.json
python -m knowledge_graph.cve_cwe_stage ingest
python -m knowledge_graph.cve_cwe_stage verify
```

Explicit fetch uses only locked URLs, verifies TLS/hashes/size, rejects redirects
and compressed responses, and never repairs mismatched cached files silently.
Prepare is offline, rejects duplicate JSON keys, verifies source pins and refuses
an existing output path. Full source files live under ignored `.cache/cve_source`.
Commit-pinned records are reproducible from that source version; captured terms
may change remotely, so preserve verified source archives for raw-byte reuse.

Namespace: `student3_cve_cwe_stage_v2`. It contains six `CWEWeakness` nodes, two
`CVESourceRecord` nodes and a metadata node. Four `CHILD_OF` and three
`HAS_WEAKNESS` edges retain the original provider/assertion provenance.

```cypher
MATCH p=(c:CVESourceRecord {namespace: 'student3_cve_cwe_stage_v2'})
  -[:HAS_WEAKNESS]->(w:CWEWeakness)
RETURN p LIMIT 20;
```

Writes use fixed parameterized templates in one data transaction. Repeated
ingestion verifies existing contents rather than overwriting them. No automatic
repair, deletion or runtime switch occurs. New staging labels/constraints and
edge meanings need Student 1's review before shared deployment. Namespaces do
not implement authorization; runtime database permissions remain separate work.

## Limits and next adoption work

These are source classifications, not evidence that an internal host runs an
affected product or was exploited. No CVSS/affected-version decision, CVE-to-ATT&CK
inference, patch recommendation, action execution or real incident association is
generated. The older offline TI fixtures and live API path are unchanged.

An opt-in graph-only follow-up is now available in
[the vulnerability graph preview](Aya_vulnerability_graph_retrieval.md); default
retrieval remains unchanged. Independent evaluation,
model-answer faithfulness, calibrated abstention and actual team incident wiring
remain pending. Existing retrieval benchmark reports are preserved and do not
claim to measure this staging graph.

Validation: **280 tests passed**, including live graph and cached embedding
checks. Repeat ingestion verified nine nodes/seven relationships and preserved
all four original weakness assertions, including the out-of-subset one. The
captured static terms include the actual license grant. The sanitized record is
`evaluation/results/cve_cwe_graph_smoke.json`. Shared schemas regenerated without
changes and `.env` was not edited.
