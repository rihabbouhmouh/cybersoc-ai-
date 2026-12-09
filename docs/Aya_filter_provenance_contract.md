# Proposed v1 addition: source filters and opt-in evidence provenance

The [CVE/CWE graph preview](Aya_vulnerability_graph_retrieval.md) additionally
proposes `official_vulnerability_excerpt` and `official_cve_cwe_relationship`
provenance kinds. Review consumer enums before opt-in; request fields remain
unchanged and the feature applies to graph mode only.

Further opt-in extension: [malware-aware retrieval](Aya_malware_aware_retrieval.md)
adds `official_attack_relationship` as a provenance content kind, using the
existing `threat_intel` evidence type and software IDs. Review consumer enums
before enabling it; request fields are unchanged.

Follow-up proposal: [official ATT&CK preview](Aya_official_retrieval_preview.md)
expands provenance content/review/validation enums and permits an absent/null
review date for official excerpts awaiting review. Closed-enum consumers must
update before the preview is enabled; the default development wire shape stays
unchanged.

This checkpoint changes the retrieval contracts by adding optional fields. It does
not add/change HTTP routes or alter CVE enrichment contracts. Team review is
required before treating the additions as frozen integration contracts.

## Exact JSON additions

RetrievalRequest and the echoed RetrievalResult request fields may include:

```json
{
  "filters": {
    "source_types": ["mitre"],
    "source_refs": ["T1110"]
  },
  "include_provenance": true
}
```

With include_provenance=true, each evidence item includes optional provenance:

```json
{
  "source_url": "https://attack.mitre.org/techniques/T1110/",
  "content_kind": "project_authored_summary",
  "corpus_version": "development-corpus-v1",
  "content_sha256": "<SHA-256 of text_excerpt UTF-8 bytes>",
  "manifest_sha256": "<SHA-256 of canonical review manifest>",
  "review_status": "development_source_checked",
  "validation_status": "manifest_matched",
  "reviewed_on": "2026-11-09"
}
```

Hash placeholders here are explanatory, not valid fixtures. Full valid examples
are in contracts/examples/retrieval_filtered_request.json and
retrieval_filtered_result.json. Generated RetrievalRequest/Result/ToolResult schemas
are updated together. schema_version remains 1.0 under the agreement's optional
additive v1 rule. The team must review/accept that compatibility decision.

## Compatibility and filter semantics

- Both additions are optional. Old payloads still validate. Without an effective
  filter or provenance opt-in, serialization keeps the legacy JSON shape (no new
  filters/include_provenance/provenance keys). An archived response is tested for
  exact JSON round-trip equality.
- include_provenance defaults false. False is canonically omitted. Provenance is
  absent unless requested, rather than populated with null/made-up metadata.
- filters defaults to an empty object; an empty object is canonically omitted.
  filters:null is rejected. Each dimension omitted or null means unrestricted.
  An explicitly empty source_types/source_refs list means allow no sources.
- Values in one list are OR; source_types and source_refs are AND. Matching is
  exact and case sensitive. Unknown but syntactically valid source refs yield no
  matches. No fallback broadens a filter to make results nonempty.
- Source types are mitre, cve, soc_log, threat_intel. Only mitre documents are in
  the current retrieval corpus, so selecting cve does not invoke the CVE tool.
  Live CVE responses are not automatically added to retrieval indexes.
- Type lists are bounded to 20 entries, ref lists to 50 entries and each ref to
  1-200 characters. Duplicates and unknown filter fields are rejected. Existing
  whole-tool input limits still apply to the combined JSON request.
- A client using the older extra-forbid models can keep making old calls, but
  must update models before opting into the new request/response fields. Do not
  send opt-in responses to an old strict consumer without coordination.

## Retrieval behavior

Qdrant source filters are conditions on stored source_type/source_ref fields in
the search query before top_k. Neo4j filters follow candidate aggregation but
precede sorting/limit, using fixed parameterized predicates. Hybrid passes the
same filters into both branches before RRF fusion. Tool/hybrid boundaries also
reject a backend result outside the requested filters.

An empty vector allowlist skips query embedding after the database/index checks.
Both hybrid backends still must succeed; a filtered empty result is not a hidden
fallback on an outage. No-RAG stays database-free and returns no evidence while
echoing any effective filters/opt-in flag.

No re-ingestion, index reset or graph migration is needed for this addition;
existing verified source metadata is sufficient. The ingestion manifest is not
changed by this checkpoint. Filters are relevance controls, not incident access
authorization, tenant isolation, RBAC or a substitute for a server-owned policy.

## Provenance and quality meaning

Metadata is constructed from documents and the review manifest after validation,
not generated by a model. content_sha256 identifies exactly the evidence excerpt
in this baseline; source record metadata is covered by the manifest digest.
URL/ref consistency and excerpt/hash consistency are validated in Evidence.

review_status describes the existing development source-check scope. It is not
independent human approval, current threat validation or proof of correctness.
validation_status says the record matched the pinned manifest. It does not attest
the model binary, database administrator or all graph incident relationships.
No numerical quality/confidence score is fabricated. Existing score remains the
mode-specific ranking score; it is not truth probability.

Hybrid preserves identical provenance for shared evidence IDs; conflicting
provenance is an error. Retrieval timestamps remain the underlying retrieval times.
Only project-authored summaries are in this provenance schema for now. Live CVE
records use the separate enrichment record schema and must not be mislabeled.

## Commands and checks

```powershell
$env:HF_HUB_OFFLINE = '1'
.\.venv\Scripts\python.exe -m rag.cli query "password guessing" --mode hybrid --source-type mitre --source-ref T1110 --include-provenance --top-k 3
.\.venv\Scripts\python.exe -m rag.cli query "password guessing" --mode vector --source-type cve
.\.venv\Scripts\python.exe -m rag.export_schemas
$env:CYBERSOC_GRAPH_INTEGRATION = '1'
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

The first query should return only T1110 with provenance. The second should return
empty evidence; it does not mean CVEs are absent from a host. Repeat --source-ref
or --source-type to allow multiple values. Empty allowlists can be sent via JSON
tools rather than CLI flags. These commands need the existing initialized local
indexes. Tests include pre-limit filtering, list intersections, empty allowlists,
legacy compatibility, metadata validation and live Neo4j filtering.

Earlier development comparison reports remain historical, unfiltered runs; no
new ranking/quality benchmark is claimed by this checkpoint.

Verified for this checkpoint: 97 tests passed with live Neo4j integration enabled.
A real hybrid call through the JSON tool returned only T1110 when restricted to
that source, with matching source URL, content/manifest hashes and review status.
The archived legacy result fixture round-trips without added keys. The retrieval
HTTP route does not yet exist, so backend OpenAPI is unchanged; Student 4 should
generate consumer/OpenAPI types when that route is integrated.

## Notify the team and push

> Student 3 proposes optional v1 request fields filters.source_types,
> filters.source_refs and include_provenance, plus opt-in evidence.provenance.
> Existing calls retain their old JSON shape. Updated schemas, valid examples and
> compatibility tests are included. Please review docs/Aya_filter_provenance_contract.md
> and regenerate consumer models before opting in. Filters apply before top_k in
> vector/graph/hybrid; they are not authorization. HTTP routes and TI contracts are
> unchanged. No ingestion/migration is needed for this addition.

Suggested commit: `Add optional retrieval filters and evidence provenance`.
