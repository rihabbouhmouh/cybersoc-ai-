"""Build a Markdown baseline report from committed measured development artifacts."""
import argparse
import json
from pathlib import Path

from rag.manifest import canonical_hash, load_manifest, manifest_digest
from rag.model_lock import lock_digest

ROOT = Path(__file__).resolve().parents[1]
MODES = ("no_rag", "vector", "graph", "hybrid")


def load_comparison(directory):
    directory = Path(directory)
    reports = {mode: json.loads((directory / f"{mode}_development.json").read_text(encoding="utf-8")) for mode in MODES}
    comparison = json.loads((directory / "comparison_development.json").read_text(encoding="utf-8"))
    for key in ("dataset_sha256", "corpus_sha256", "k"):
        if len({report[key] for report in reports.values()}) != 1:
            raise ValueError("Comparison mixes incompatible datasets, corpora or k")
    case_ids = [[case["case_id"] for case in report["cases"]] for report in reports.values()]
    if any(ids != case_ids[0] for ids in case_ids) or not case_ids[0] or len(set(case_ids[0])) != len(case_ids[0]):
        raise ValueError("Comparison case IDs are inconsistent or duplicated")
    for mode, report in reports.items():
        if report["mode"] != mode or comparison["summaries"][mode] != report["summary"]:
            raise ValueError("Comparison summary is stale or mislabeled")
    return reports


def build(directory=ROOT / "evaluation/results"):
    directory = Path(directory)
    reports = load_comparison(directory)
    robustness = json.loads((directory / "robustness_development.json").read_text(encoding="utf-8"))
    integrity = json.loads((directory / "embedding_integrity_check.json").read_text(encoding="utf-8"))
    if integrity["embedding_lock_sha256"] != lock_digest():
        raise ValueError("Embedding integrity report does not match the current lock")
    if robustness["review_manifest_sha256"] != manifest_digest(load_manifest()):
        raise ValueError("Robustness report does not match the reviewed corpus")
    rows = "\n".join(f"| {mode} | {reports[mode]['summary']['recall_at_k']:.4f} | {reports[mode]['summary']['mrr_at_k']:.4f} |" for mode in MODES)
    negatives = "\n".join(f"| {mode} | {robustness['summary'][mode]['nonempty_rate_on_unanswerable']:.0%} |" for mode in MODES)
    fingerprints = {mode: canonical_hash(report) for mode, report in reports.items()}
    negative_count = len({row["case_id"] for row in robustness["cases"] if row["kind"] == "unanswerable"})
    challenge_count = len({row["case_id"] for row in robustness["cases"]})
    abstention_section = ""
    study_path = directory / "abstention_development.json"
    if study_path.exists():
        study = json.loads(study_path.read_text(encoding="utf-8"))
        if (study["review_manifest_sha256"] != manifest_digest(load_manifest()) or
            study["embedding_lock_sha256"] != lock_digest()):
            raise ValueError("Abstention report does not match the current corpus/model locks")
        if study["runtime_policy_changed"] or study["deployment_approved"]:
            raise ValueError("Abstention report is not the unapproved offline study expected here")
        cal = study["experimental_selection"]["metrics"]
        val = study["validation_metrics"]
        abstention_section = f"""## Offline abstention development study (not deployed)

A separate study used 12 calibration and 12 validation queries, with six positives
and six negatives per split. Both sets are project-authored development data,
not independent final tests. Selection was fixed before validation was collected;
gold source labels were not passed as retrieval filters.

The chosen normalized vector cutoff was {study['experimental_selection']['threshold']:.8f}.
Calibration balanced accuracy was {cal['balanced_accuracy']:.4f}; validation balanced
accuracy was {val['balanced_accuracy']:.4f}. Validation accepted {val['tp']} of
{val['tp'] + val['fn']} answerable queries and {val['fp']} of {val['fp'] + val['tn']}
unanswerable queries. Rejecting {val['fn']} answerable queries makes this candidate
too restrictive. A tiny observed zero false-accept count is not a safety guarantee.

The failure is retained and no runtime cutoff is enabled. This feature/threshold
cannot be transferred to graph priorities or hybrid RRF. See
[study protocol](Aya_abstention_study.md) and evaluation/results/abstention_development.json.

"""
    return f"""# Aya — Student 3 retrieval, graph and threat-intelligence baseline report

## Scope and implementation

This report describes Student 3's independently executable prototype. It is not
the final team report or a completed SOC platform. No Qwen/Phi generation,
LangGraph investigation, dashboard, approval or response execution is demonstrated.
The backend's basic health endpoints do not certify retrieval readiness.

Implemented: one typed No-RAG/Vector/Graph/Hybrid retrieval interface; Qdrant
ingestion and a proposed Neo4j entity/relationship schema; source-linked public
fixtures and review gates; RAG/KG/CVE tools with validated JSON and explicit
errors; filtering and opt-in provenance; a pinned embedding baseline; local
status/telemetry; development evaluation and reviewer grounding scaffolding.

The current corpus contains {len(load_manifest().documents)} project-authored MITRE summaries. Graph incidents and
the CVE-2099-0001 graph node are fictional. CVE enrichment fixtures are separate
source-linked summaries; optional live lookups are not automatically ingested.

## Retrieval experiments

The recorded positive comparison uses {len(reports['vector']['cases'])} development
queries, {reports['vector']['corpus_documents']} documents and k={reports['vector']['k']}. Queries/relevance labels
were authored with knowledge of the corpus; graph lookup terms overlap that
vocabulary. This is not an independent held-out benchmark. No terms/labels were
changed to hide the reported failure cases.

| Mode | Recall@{reports['vector']['k']} | MRR@{reports['vector']['k']} |
| --- | --- | --- |
{rows}

These are historical baseline runs, before later integrity/observability guards.
Their latency must not be described as current serving performance. No-RAG recall
is zero by definition for retrieved evidence, not a statement about LLM answers.
Hybrid fetched a larger candidate pool before equal-weight RRF; these runs do
not isolate fusion from candidate-depth effects or establish general superiority.

## Negative and adversarial development cases

There are {challenge_count} additional cases per mode, including {negative_count}
questions unanswerable by this corpus and untrusted-instruction/query strings.
The actual tool boundary was used.

| Mode | Nonempty context rate on {negative_count} unanswerable questions |
| --- | --- |
{negatives}

Vector/hybrid lack a calibrated abstention policy: nearest context may be
irrelevant. Returning empty context is not automatically a correct generated
answer, nor proof of security. Returned excerpt/manifest and filter checks passed;
demo graph counts stayed unchanged. There was no LLM in this test, so prompt-
injection/jailbreak success, actual secret leakage and action correctness are
not measured. Count equality is not full graph attestation.

{abstention_section}## Evidence support and faithfulness

Citation diagnostics detect unknown IDs and fabricated quotes in an authored
five-claim fixture. A contradictory claim with a real quote intentionally passes
the mechanical quote check. Consequently no automatic semantic faithfulness score
is claimed. An unfilled reviewer template and explicit support rubric are provided.
Actual generated claims, independent judgments, adjudication and held-out data
are required before reporting model faithfulness or model comparisons.

## Reproducibility and controls

Embedding: BAAI/bge-small-en-v1.5, 384 dimensions, CPU FastEmbed baseline. Exact
artifact revision/hashes and selected runtime versions are locked. Same-machine
parity checks found max difference {integrity['query_vector_max_abs_difference']}
for the smoke query and {integrity['document_vector_max_abs_difference']} for {integrity['corpus_documents_compared']}
documents. This does not establish cross-platform bitwise determinism, independent
model approval or a complete transitive/container lock.

Review gates reject unreviewed corpus changes and stale index metadata.
Candidate intake now offers metadata-only private review packets and explicit
public-content retention, with heuristic risk flags. It never auto-approves or
promotes data; see [intake workflow](Aya_candidate_intake.md).
Queries
are fixed/parameterized; source filters precede top_k. Tool errors are sanitized;
worker timeouts have platform startup/shutdown limitations. Retrieved text remains
untrusted data. Local telemetry is opt-in, pseudonymized and best-effort, not
immutable production auditing. Database-level least privilege and incident
authorization remain deployment/integration requirements.

## Artifacts and reproducibility commands

From the repository root with the initialized local services and cached model:

```powershell
.\\.venv\\Scripts\\python.exe -m rag.status
.\\.venv\\Scripts\\python.exe -m rag.demo --output .cache/student3_demo.json
.\\.venv\\Scripts\\python.exe -m evaluation.report
```

See [demo/handoff runbook](Aya_integration_demo.md),
[progress checklist](Aya_progress.md),
[grounding and robustness protocol](Aya_robustness_grounding.md),
[model lock](Aya_embedding_lock.md) and [tool operations](Aya_tool_operations.md).
Raw experiment JSON is in evaluation/results/. Rebuilding this report reads those
artifacts; it does not rerun experiments or upgrade historical results to the
latest code. The comparison loader rejects mixed datasets/corpora/k/cases and
stale summary files.

Artifact fingerprints (canonical JSON SHA-256, not signed attestations):

```json
{json.dumps(fingerprints, indent=2)}
```

## Remaining acceptance and team handoff

Team review/freeze of contracts and schema; real incident integration with
Students 2/4; deployment/telemetry with Student 1; independent model/dataset review
and broader evaluation with Student 5; calibrated rejection, fuller ingestion
review/quarantine and final end-to-end demo remain pending. Source/citation
checks alone do not solve hallucination, poisoning or excessive agency.
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/Aya_student3_report.md")
    args = parser.parse_args()
    text = build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text, encoding="utf-8")
    print("Student 3 baseline Markdown report generated from recorded artifacts")


if __name__ == "__main__":
    main()
