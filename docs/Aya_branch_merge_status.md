# Aya branch merge status — historique du 28 novembre 2026

> **Update 7 December:** the official-provenance artifact mismatch was resolved
> by Student 4's merged PR #7. Student 3 PR #8 is also merged into the common
> integration branch (`b649f83`); this does not mean the same work is on `main`.
> See [current acceptance status](Aya_independent_work_complete.md).

> **État actuel au 3 décembre :** ce document conserve l'historique d'une ancienne
> version de `main`. Il ne décrit pas la branche commune actuelle
> `integration/rihab-student2-cybersoc-ai` (`e6936f9`), qui contient déjà les agents
> et les correctifs backend Evidence/failed/cancelled. Voir
> [la vérification finale et les responsabilités restantes](Aya_final_integration.md).
> La dérive des artefacts `EvidenceProvenance` reste à synchroniser par Student 4 ;
> les anciens défauts de stockage/provenance ne sont plus des blocages actuels.
> La branche Aya déjà fusionnée `feature/aya-student1-integration-review` a été
> supprimée avec l'autorisation d'Aya ; les autres noms ont été conservés.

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
