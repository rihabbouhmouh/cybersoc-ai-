"""Generate current Student 3 status from pinned sources and recorded artifacts."""
import argparse
import json
import math
import hashlib
from pathlib import Path

from evaluation.retrieval import metrics
from rag.attack_embedding_check import verified_package
from rag.attack_relationships import load_snapshot as malware
from rag.attack_import import ROOT
from rag.manifest import canonical_hash
from rag.model_lock import lock_digest
from threat_intel.cwe_import import load_snapshot as cwes
from threat_intel.cve_import import load_snapshot as cves


def artifact(name):
    return json.loads((ROOT / "evaluation/results" / name).read_text(encoding="utf-8"))


def collect():
    attack, software, weakness, vulnerability = verified_package(), malware(), cwes(), cves()
    comparison = artifact("official_graph_lexical_development.json")
    if comparison["chunk_package_sha256"] != canonical_hash(attack) or comparison["embedding_lock_sha256"] != lock_digest():
        raise ValueError("Recorded retrieval comparison uses different source/model pins")
    dataset_raw = (ROOT / "datasets/retrieval_development.json").read_bytes()
    normalized = dataset_raw.replace(b"\r\n", b"\n")
    compatible_hashes = {hashlib.sha256(raw).hexdigest() for raw in (dataset_raw, normalized, normalized.replace(b"\n", b"\r\n"))}
    if comparison["dataset_sha256"] not in compatible_hashes:
        raise ValueError("Recorded comparison uses different queries; Git line endings alone may differ")
    dataset = json.loads(dataset_raw)
    labels = {row["case_id"]: row["relevant_source_refs"] for row in dataset["cases"]}
    table = []
    for mode in ("no_rag", "vector", "graph", "hybrid"):
        rows = [row for row in comparison["cases"] if row["mode"] == mode]
        if len(rows) != len(labels) or {row["case_id"] for row in rows} != set(labels):
            raise ValueError("Recorded cases are incomplete or duplicated")
        computed = [metrics(row["retrieved_source_refs"], labels[row["case_id"]], 3) for row in rows]
        recall = sum(row["recall_at_k"] for row in computed) / len(rows)
        mrr = sum(row["reciprocal_rank"] for row in computed) / len(rows)
        summary = comparison["summary"][mode]
        negatives = [row for row in comparison["unanswerable_checks"] if row["mode"] == mode]
        if not math.isclose(recall, summary["recall_at_3"], abs_tol=1e-12) or not math.isclose(mrr, summary["mrr_at_3"], abs_tol=1e-12):
            raise ValueError("Recorded summary does not match case results")
        nonempty = sum(row["nonempty_context"] for row in negatives)
        if len(negatives) != summary["unanswerable_cases"] or nonempty != summary["unanswerable_nonempty_context"]:
            raise ValueError("Recorded negative-case accounting differs")
        table.append(f"| {mode} | {recall:.4f} | {mrr:.4f} | {nonempty}/{len(negatives)} |")
    graph_checks = [("official_malware_graph_smoke.json", "relationship_snapshot_sha256", software),
                    ("cwe_graph_smoke.json", "snapshot_sha256", weakness),
                    ("cve_cwe_graph_smoke.json", "snapshot_sha256", vulnerability)]
    for name, key, source in graph_checks:
        check = artifact(name)["verification"]
        if not check["verified"] or check[key] != canonical_hash(source):
            raise ValueError("Recorded graph verification uses a different snapshot")
    return {"techniques": attack["technique_count"], "chunks": len(attack["chunks"]),
            "malware": len(software["malware"]), "uses": len(software["relationships"]),
            "cwes": len(weakness["records"]), "cwe_version": weakness["version"]["ContentVersion"],
            "cves": len(vulnerability["records"]), "assertions": len(vulnerability["weakness_assertions"]),
            "in_subset": sum(row["weakness_in_subset"] for row in vulnerability["weakness_assertions"]),
            "rows": table, "fingerprints": {"attack_chunks": canonical_hash(attack),
                "malware": canonical_hash(software), "cwe": canonical_hash(weakness), "cve": canonical_hash(vulnerability),
                "official_comparison": canonical_hash(comparison), "embedding_lock": lock_digest()}}


def build():
    data = collect()
    return f"""# Student 3 current implementation and acceptance status

Generated from committed source snapshots and recorded results. This is a module
status report, not proof of a completed team platform or a new live verification.
The older Aya_student3_report.md remains the historical authored-corpus report.

## Implemented scope

The default development corpus has nine authored technique summaries and
synthetic incident relationships. No-RAG, vector, graph and hybrid retrieval
share typed JSON tools, filters, provenance, sanitized errors and worker deadlines.
Embedding artifacts/runtime are pinned; over-limit input is rejected before
inference. Source pinning, intake checks, local telemetry and CI scaffolding exist.

Official opt-in knowledge contains:

- {data['techniques']} official ATT&CK parent techniques in {data['chunks']} lossless source chunks.
- {data['malware']} malware records and {data['uses']} genuine USES relationships.
- {data['cwes']} CWE records (captured API version {data['cwe_version']}).
- {data['cves']} full CVE records with {data['assertions']} provider-attributed weakness assertions;
  {data['in_subset']} assertions link to weaknesses in the imported subset.

All official content remains review pending. Malware graph/hybrid evidence and
explicit-ID CVE/CWE graph retrieval are separate opt-ins. Vulnerability-aware
vector/hybrid indexing is not implemented. Real host vulnerability or infection
findings are not inferred from these source relationships.

The incident graph-view helper/schema/example are ready for Student 4 review.
The current adapter reads only reviewed synthetic incident namespaces. Student 4
still owns the public route, authentication and canonical incident checks.

## Recorded official technique-only development comparison

Same 12 authored positive cases, top_k=3; two unanswerable development cases.
These are source-aware development results, not held-out accuracy or SLM scores.

| Mode | Recall@3 | MRR@3 | Unanswerable cases with nonempty context |
| --- | --- | --- | --- |
{chr(10).join(data['rows'])}

The lexical graph improvement followed observation of the exact-only preview's
failure. Labels/sources were not changed, but the set remains development data.
Two negative cases cannot establish reliable abstention. Vector/hybrid still
return context when they should not support an answer. No runtime score cutoff
was adopted; the earlier calibration/validation experiment failed to generalize.

Source-derived malware and CVE/CWE checks demonstrate tool integration only.
They reuse source knowledge as expectations and are not independent quality
benchmarks. Historical latency reports are descriptive, not controlled capacity
measurements. Actual model-answer semantic support remains unmeasured.

Final evaluation tooling now includes frozen reviewed-dataset runs and private
model-answer capture with exact evidence/prompt binding, native token budgeting
and blank human review worksheets. Transport fixtures validate the harness;
they do not establish actual model quality. Independent preparation is ready
for team review; see Aya_independent_work_complete.md for remaining owner inputs.

## Acceptance work still required

1. Review/merge the branch chain; freeze optional provenance and graph-view contracts.
2. Wire one authorized real incident through canonical backend IDs, agents, tools
   and the UI. Synthetic examples do not establish end-to-end integration.
3. Obtain independently authored/adjudicated evaluation cases and freeze a final
   split. Run the agreed retrieval configurations and review actual SLM answers.
4. Evaluate answerability/abstention without reusing final labels for tuning.
5. Enforce real database permissions, incident authorization and deployment controls;
   verify model/monitoring/Wazuh operation with Student 1.
6. Update final results and record the team's maximum-five-minute demo/report.

More source imports are optional scope decisions, not substitutes for these
acceptance steps. NVD specifically is not required by the supplied brief.
See Aya_student3_handoff.md for review order and ownership.

## Artifact fingerprints

Canonical JSON hashes identify the recorded source/result versions. They are
consistency controls, not signatures or independent review approvals.

```json
{json.dumps(data['fingerprints'], indent=2)}
```
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/Aya_student3_current_status.md")
    args = parser.parse_args()
    report = build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print("Current Student 3 report generated after source/result consistency checks")


if __name__ == "__main__":
    main()
