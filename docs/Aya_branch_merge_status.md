# Aya branch merge status — historique du 28 novembre 2026

> **État actuel au 3 décembre :** ce document conserve l'historique d'une ancienne
> version de `main`. Il ne décrit pas la branche commune actuelle
> `integration/rihab-student2-cybersoc-ai` (`e6936f9`), qui contient déjà les agents
> et les correctifs backend Evidence/failed/cancelled. Voir
> [la vérification finale et les responsabilités restantes](Aya_final_integration.md).
> La dérive des artefacts `EvidenceProvenance` reste à synchroniser par Student 4 ;
> les anciens défauts de stockage/provenance ne sont plus des blocages actuels.
> La branche Aya déjà fusionnée `feature/aya-student1-integration-review` a été
> supprimée avec l'autorisation d'Aya ; les autres noms ont été conservés.

> Update 2026-12-02: this is the historical 2026-11-28 audit. Student 4 has since
> published fixes for per-incident evidence identity and failed/cancelled results;
> Student 2 preserves full evidence and propagates provenance/trace metadata.
> See [the current verification for Rihab](Aya_verification_Rihab_20261202.md)
> for tested references, current results and remaining acceptance work. The
> earlier findings below must not be read as assertions about the newer branches.

## Published safe subset

The workspace was fast-forwarded to the team's main at `3ff5c6c`. The
`feature/aya-student1-integration-review` branch was merged, preserving history.
It adds Qdrant configuration compatibility, infrastructure path fixes and
optional official ATT&CK graph staging without changing EvidenceProvenance.

The standalone Student 3 CI fix `8ee1c44` was cherry-picked as `1af7335`.
Only its workflow, pytest allowlist, regression test and CI guide were applied.
The other changes on the latest Aya branch were not included.

All existing branch names were retained at Aya's request. No branch, commit,
database, secret file or model artifact was deleted. Teammates' feature branches
were not merged or rewritten.

## Remaining integration conflict: Student 4 (hafs-a0)

Git reports no text conflicts for any of the 13 Aya branches against the inspected
main. However, the full combined merge fails Student 4's existing
`tests/test_api_v1.py::test_openapi_file_is_up_to_date[sqlite]`.

`rag/contracts.py` on the pending branches expands EvidenceProvenance with:

- Official excerpt and relationship content kinds.
- `pending_source_review` and `pinned_snapshot_matched` states.
- An optional/null `reviewed_on` for pending official content.

The committed `contracts/openapi.json` and generated
`frontend/src/api/schema.d.ts` still describe the older authored-summary model.
This is a contract/artifact compatibility conflict, not a Git conflict marker.
Do not bypass the failing check or regenerate a shared contract simply to hide it.

Student 4 and Aya should review these fields together, then update the API
artifact and frontend types in the same reviewed integration change. Re-run the
backend contract/API/database checks and frontend checks. The read-only incident
graph view is also a proposed consumer contract; the public route remains owned
by Student 4. Student 2 should be notified of the accepted evidence metadata.

All twelve branches below contain the earlier official-provenance change, so
merging any of their tips would bring in the same unresolved compatibility issue.
The latest `feature/aya-answer-evaluation-handoff` already contains their full
history; one reviewed integration merge will be sufficient after agreement.

- `feature/aya-answer-evaluation-handoff`
- `feature/aya-incident-graph-adapter`
- `feature/aya-malware-aware-retrieval`
- `feature/aya-official-attack-retrieval`
- `feature/aya-official-cve-cwe-links`
- `feature/aya-official-cwe-import`
- `feature/aya-official-graph-matching`
- `feature/aya-official-malware-relationships`
- `feature/aya-retrieval-token-guards`
- `feature/aya-reviewed-evaluation-runner`
- `feature/aya-student3-handoff`
- `feature/aya-vulnerability-graph-retrieval`

## Recorded validation

On the full proposed merge: Student 3 offline tests passed (326 passed, 12 skipped)
and shared contract tests passed (70 passed), but the OpenAPI consistency check
failed. That full merge was aborted in a private validation worktree.

On the selected infrastructure + CI subset:

- Student 3: 218 passed, 4 skipped.
- Student 4 contract/API/database suite: 131 passed, 60 skipped.
- PostgreSQL variants were skipped locally because no test database was configured;
  live graph/model/tokenizer checks depend on optional services/dependencies.
- Shared API models, OpenAPI and frontend types were not edited.

These are local checks in an isolated dependency environment. They do not claim
full SOC integration, independent quality evaluation or a local PostgreSQL run.
Check the exact published main commit's GitHub Actions results as well.

You can continue baseline work on main. The newer official retrieval, graph-view
and evaluation features remain safely on the pending Aya review branch until
Student 4's contract review is resolved.

## Published teammate work and remaining integration audit

Inspected on 2026-11-28 after fetching remote references. Published on a feature
branch does not mean merged into main. This audit made no additional merges,
commits, pushes or changes to teammates' implementation files.

| Published reference | What is available | What is still missing for integration |
| --- | --- | --- |
| main at `8264b42` | Student 4's FastAPI, SQL database, evidence endpoint, approval gate and React dashboard; safe Aya infrastructure/CI subset | Backend still constructs MockRunner by default; no public incident graph route or graph UI is present |
| feature/student2-langgraph at `6a82584` | LangGraph triage/investigation/response, four-mode tool routing, bounded retries, offline CVE enrichment, typed action proposals, InvestigationResult adapter and separate CI | Not merged into main; actual evidence objects are not retained in state; real backend runner/model integration is not implemented |
| feature/student1 at `4ffa095` | Docker startup script and one-shot RAG image/Compose definition | Not merged; infra/README.md has a text conflict with main; the RAG service does not receive QDRANT_API_KEY |
| feature/aya-answer-evaluation-handoff at `8ee1c44` | Remaining official-source retrieval/graph previews, graph-view helper and final evaluation tooling | Still pending Student 4's evidence metadata/OpenAPI/frontend review described above |

Student 2's mapping from public modes (vector_rag, graph_rag, hybrid_rag) to
retrieval modes (vector, graph, hybrid) is now implemented. This does not require
renaming the existing retrieval API values. Their completed-result adapter
requires real classification/confidence/model metadata; it does not supply
those missing model outputs itself. In-memory LangGraph checkpointing is present;
it does not establish durable workflow recovery across process restarts.

### Concrete integration gaps, in priority order

| Priority | Finding and evidence | Owners and required next step |
| --- | --- | --- |
| 1 | New EvidenceProvenance kinds/states and optional review date differ from committed OpenAPI/frontend types | Aya + Student 4: review the pending contract and regenerate/review both generated artifacts together before merging the remaining Aya stack |
| 2 | agents/investigation.py returns evidence_ids only; it does not request include_provenance or preserve the returned Evidence objects | Student 2 + Aya: agree an internal state field for complete validated evidence and provenance/trace propagation. Student 4's runner must persist those objects for the existing evidence endpoint. Do not recreate excerpts from IDs or invent evidence |
| 2 | Retrieval evidence IDs identify source material and can repeat; backend/db/models.py makes evidence_id globally unique and attaches each row to one incident | Aya + Student 4: agree source identity versus incident/retrieval occurrence identity and idempotency. Consider an association model or agreed occurrence-ID mapping; do not silently change tool IDs, skip evidence, or reassign another incident's row |
| 2 | backend/store.py chooses resolved whenever there are no proposals, even when the runner's InvestigationResult is failed | Students 2/4: agree failed, review-required and successful-no-action transitions before replacing MockRunner. A tool outage must not become a resolved incident |
| 3 | SqlStore defaults to MockRunner; the API/UI therefore still show synthetic analysis, not Student 2's graph or real RAG/model results | Students 2/4 + Aya: implement the runner boundary, persist actual evidence/proposals and pass genuine result metadata. Exercise failures as well as success |
| 3 | Neo4j incident links use demo-inc-ssh/demo-inc-phishing; backend intake generates inc-* IDs, and its alert_ids currently contain event IDs | Aya + Student 4: freeze event/alert/incident/host/user/IP mapping and ingestion authority; then implement idempotent real-incident graph ingestion. Do not infer host infection/vulnerability from a knowledge-source relationship |
| 3 | The pending graph-view helper reads synthetic namespaces only; no GET /api/v1/incidents/{id}/graph route or dashboard graph view is implemented on main | Student 4 + Aya: review the view payload, canonical incident existence/access checks, graph namespace and query limits, then connect the route and UI |
| 3 | Student 1's Compose requires an API key on Qdrant but omits it from the RAG container environment | Student 1 + Aya: forward the private QDRANT_API_KEY explicitly and verify authenticated retrieval. Agree cache initialization and database migration/re-ingestion before switching stacks; no volume deletion |
| 4 | Model serving is configured with a mutable llama.cpp image and HF selection; published agents currently build a retrieval-count summary instead of calling an SLM | Model/infra owner + Student 2: provide an agreed running model/build/artifact and actual generation path, then use Aya's prepared capture/review harness |
| 4 | Final independently reviewed incidents, actual model-answer support judgments and integrated demo are not established by these published modules | Aya + evaluation/model owner + team: freeze the accepted configuration/split, run all four retrieval modes and genuine answer review, then finish the report and maximum-five-minute demo |

### Targeted checks performed for this audit

All probes were isolated under ignored .cache or used throw-away in-memory SQLite.
No real database, incident, model endpoint or response action was used.

- Agent payload probe on Student 2's published source, with a synthetic retrieval
  response: investigation completed and preserved evidence IDs, but returned no
  full evidence field; include_provenance was false. This was not a live LangGraph
  or real model execution.
- Evidence storage probe: the first synthetic incident stored a source evidence
  ID; storing that same ID for a second synthetic incident raised IntegrityError.
  This confirms the current global uniqueness boundary, not a live outage.
- Failure-status probe: a synthetic runner returned InvestigationResult failed;
  the persisted incident status became resolved. No actual tools/model were called.
- Docker Compose config was rendered in Student 1's declared file order using
  synthetic placeholder secrets only: Qdrant required a key, the RAG service did
  not receive it. No services were started and the real .env was not read.
- Git merge simulation against current main: Student 1 conflicts in
  infra/README.md; Student 2 merges textually cleanly. A clean text merge still
  does not resolve the evidence/OpenAPI compatibility issue.

The committed module CI results recorded earlier remain distinct from these
targeted probes. This audit is not a new full-suite, container build or end-to-end
platform validation. Synthetic probes do not measure model quality.

### Recommended next sequence

1. Resolve evidence metadata, identity/persistence and failure-state decisions with
   Students 2/4. These are concrete review inputs, not a need to rebuild retrieval.
2. After agreement, merge the pending source/contract changes and implement the
   real backend runner + full evidence persistence. Keep the existing public
   request/result shapes unless the team explicitly accepts a change.
3. Aya wires canonical incident ingestion into Neo4j; Student 4 connects the graph
   route/UI. Student 1 resolves startup documentation and authenticated container
   configuration. Verify the actual selected model and initialized source indexes.
4. Demonstrate one incident from intake through real retrieval/model explanation
   to UI evidence and approval. Also test two incidents sharing a technique,
   repeated investigation, empty retrieval, invalid tool output and tool outage.
5. Run the frozen independent comparison and real answer-support review, then
   replace pending report sections with genuine results and record the team demo.

Additional NVD/reputation providers or larger corpora are optional scope choices.
The immediate work is integration and evaluation of the components already built.
Prepared locally for Aya's review; publishing is left to Aya.
