# Student 3 integration handoff

Checked against fetched origin/main at `8d32822` on 2026-11-14: the checkpoints
below were not merged into main. Refresh remote refs/ancestry before acting;
this is a dated observation. No merge was performed by this handoff.

## Review order

Each branch starts from the preceding branch. Review parent-to-child diffs to
separate checkpoint changes. Maintainers can merge in order, or review/merge an
aggregate integration PR after reviewing its component changes. Do not blindly
squash/merge dependent PRs without rechecking their bases and remaining diffs.

| Order | Branch | Commit | Focus |
| --- | --- | --- | --- |
| 1 | feature/aya-student1-integration-review | 474785d | Infra compatibility and official graph staging |
| 2 | feature/aya-official-attack-retrieval | ce037a5 | Official preview/provenance and UTF-8 workers |
| 3 | feature/aya-official-graph-matching | aec88b8 | Source-only lexical anchors and diversity |
| 4 | feature/aya-official-malware-relationships | 76adc55 | Official malware/USES subset |
| 5 | feature/aya-malware-aware-retrieval | 8c20e5e | Relationship evidence and hybrid reservation |
| 6 | feature/aya-retrieval-token-guards | f52487e | Reject over-limit embedding inputs |
| 7 | feature/aya-official-cwe-import | c05ea48 | Official CWE subset/hierarchy |
| 8 | feature/aya-official-cve-cwe-links | 4d16b9c | CVE records and CNA/ADP attribution |
| 9 | feature/aya-incident-graph-adapter | b16552e | Proposed visualization model/helper |
| 10 | feature/aya-vulnerability-graph-retrieval | 9514bbb | Explicit-ID CVE/CWE graph lookup |
| 11 | feature/aya-student3-handoff | 7633f6e | Consolidated reports and ownership |
| 12 | feature/aya-reviewed-evaluation-runner | 75c86b1 | Frozen independent-dataset runner |
| 13 | feature/aya-answer-evaluation-handoff | This checkpoint | Model-answer capture, Windows deadline fix and readiness checklist |

The current checkpoint follows order 12. Keep .env, .cache, databases and model
weights out of Git. Review contracts, source data and licensing as well as code.
Test counts do not establish production readiness or full SOC integration.

## Concrete owner handoffs

| Owner | Required next step |
| --- | --- |
| Student 1 | Review infra fixes/staging schemas; agree database migration, read-only permissions and secrets; verify model/monitoring/Wazuh runtime |
| Student 2 | Integrate rag.tools.rag_tool / knowledge_graph_tool and threat_intel.tools.threat_intelligence_tool; distinguish empty success from errors and handle deadlines/long queries |
| Student 4 | Review IncidentGraphResult/example; call get_incident_graph after incident existence/access checks, using a threadpool in async handlers; own the HTTP route |
| Student 5 | Review sources/model choices; independently author/adjudicate final cases; provide actual model outputs for support review |
| Student 3 | Resolve review comments, freeze accepted configuration, wire ingestion to agreed canonical IDs, and run final retrieval/evidence evaluation |

The current incident helper supports synthetic namespaces only. Real backend
UUIDs do not automatically acquire graph data. Agree alert/host/user/IP mapping
and ingestion authority. Never expose ingestion or arbitrary Cypher to models or
the browser. Logical namespaces are not database authorization.

## Contract changes to review

- Optional source filters and opt-in provenance.
- Official excerpt/relationship provenance kinds, pending-review states and an
  omitted/null review date for pending official content.
- Proposed IncidentGraphResult visualization payload, separate from RAG evidence.
- Existing validation error behavior when queries exceed embedding token limits.

No public incident HTTP route is introduced by Student 3. Review consumer enums
before enabling official features. Pins detect changes relative to checked-in
files; they grant no independent source approval.

## Baseline smoke commands

With existing initialized databases and the verified cached model:

```powershell
$env:RETRIEVAL_CORPUS = 'development'
$env:OFFICIAL_MALWARE_GRAPH = '0'
$env:OFFICIAL_VULNERABILITY_GRAPH = '0'
$env:HF_HUB_OFFLINE = '1'
python -m rag.status --output .cache/student3_status_now.json
python -m rag.demo --output .cache/student3_demo_now.json
python -m knowledge_graph.incident_view demo-inc-ssh
```

These checks do not validate the entire team stack. The new infra Compose project
uses different volumes and conflicts with current database ports. Starting it is
not migration; never resolve this with down -v. Follow feature guides before
switching profiles. Malware applies to graph/hybrid; vulnerability lookup applies
only to graph. Vulnerability-aware vector/hybrid indexing is not implemented.

## Final acceptance path

Demonstrate one real incident through authorized backend intake, agent/tool
retrieval, actual model explanation with source support, and UI evidence/graph
display. Test approval/execution/audit with their team owners before claiming
the full workflow. Then evaluate a frozen independently reviewed final incident
set, assess real model answers, finalize the report and record the team's
maximum-five-minute demo. Development metrics and source-derived smoke cases
are engineering checks, not substitutes for the final study.

The current report can be regenerated offline with
`python -m evaluation.current_report`. It rejects changed query/source/model pins,
stale metric summaries and inconsistent recorded graph fingerprints. Four focused
tests passed for this reporting checkpoint. This is not a new live verification
of databases or hosted CI. Runtime code, API contracts and private .env are unchanged.
