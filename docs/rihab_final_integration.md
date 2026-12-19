# CyberSOC AI - Final Integration Report

**Contributor:** Rihab Bouhmouch - Student 2
**Date:** 2026-12-19
**Branch:** feature/rihab-canonical-graph-integration

## 1. Objectives

- Validate the complete SOC workflow with the real Qwen model.
- Integrate PostgreSQL, Qdrant and Neo4j.
- Display incident topology in the frontend.
- Synchronize synthetic incidents with the canonical graph.
- Reduce unsupported brute-force classifications.
- Preserve human review and sandbox execution.

## 2. Integration improvements

### RAG connectivity

The local Qdrant authentication mismatch was corrected through
local environment configuration.

All four retrieval modes were validated:
no_rag, vector, graph and hybrid.

No credentials are included in this report.

### Canonical incident graph

The backend graph adapter builds validated incident snapshots
from persisted PostgreSQL records.

The simulator supports optional synchronization using --sync-graph.

Protections include:

- Explicit opt-in.
- Local backend and integration database restrictions.
- Dedicated synthetic Neo4j namespace.
- Simulator source and event identity validation.
- Incident-scoped write authorization.
- HTTP redirects disabled in graph synchronization mode.
- Connection cleanup on success and failure.

The frontend displays an SVG topology using actual graph nodes
and relationships returned by the backend.

### Qwen semantic validation

The system prompt was improved to distinguish authentication
attacks from other suspicious activities.

A conservative lexical validation layer rejects unsupported
brute-force classifications by returning insufficient_information.

Existing output validation and security checks are preserved.

## 3. Real model evaluation

Five synthetic scenarios were evaluated with Qwen3-1.7B.

| Strategy | Correct | Abstention | Incorrect |
|---|---:|---:|---:|
| Initial prompt | 3/5 | 0/5 | 2/5 |
| Improved prompt | 4/5 | 0/5 | 1/5 |
| Few-shot prompting | 3/5 | 0/5 | 2/5 |
| Improved prompt + semantic validation | 4/5 | 1/5 | 0/5 |

Final observed accuracy: 80%.
Final observed abstention rate: 20%.
Final observed misclassification rate: 0%.

The port scan scenario remains an abstention, not a correct
classification.

## 4. End-to-end validation

### SSH brute force

Incident: inc-8badab3a7a31

- Classification: suspected_brute_force.
- Five retrieved evidence items.
- Human review and approval completed.
- Sandbox ticket execution succeeded.
- Incident resolved.
- Canonical graph: 3 nodes and 2 relationships.

### Port scan after semantic validation

Incident: inc-22ba792a0ee0
Investigation: inv-4d184d6cfc63

- Severity: medium.
- Classification: insufficient_information.
- Confidence: unknown, provisional.
- Five retrieved evidence items.
- MITRE T1046 ranked first.
- Investigation duration: 22 seconds.
- Human review and approval completed.
- Sandbox ticket execution succeeded.
- Incident resolved.
- Canonical graph: 3 nodes and 2 relationships.

Topology:

IP 198.51.100.23 -> Alert TCP port scan detected -> Host host-02

## 5. Test results

| Test suite | Passed |
|---|---:|
| Student 2 targeted tests | 95 |
| Alert simulator | 19 |
| Graph adapter | 9 |
| Frontend GraphView | 5 |
| Total | 128 |

Additional earlier validations:

- Canonical Neo4j integration: 18 passed.
- Backend API regression: 92 passed.
- Human review and sandbox workflow: 62 passed.
- Frontend TypeScript typecheck and production build succeeded.

These results were obtained in separate test runs at different
integration stages. They are not a single full-suite result.

## 6. Local demonstration

Activate the Python environment:

    .\.venv-rag\Scripts\Activate.ps1

Set the dedicated graph namespace:

    $env:NEO4J_INCIDENT_NAMESPACE = "student3_soc_rihab_demo_v1"

Start the backend:

    python -c "from dotenv import load_dotenv; load_dotenv('.env'); import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port=8000)"

Start the frontend in a separate terminal:

    cd frontend
    pnpm dev

Generate synthetic incidents from the repository root:

    python scripts/alert_simulator.py --scenario ssh_brute_force --sync-graph

    python scripts/alert_simulator.py --scenario port_scan --sync-graph

The dedicated synthetic graph namespace must already have been
initialized by an authorized operator.

Open http://localhost:5173/ and run an investigation.
Review and approve appropriate sandbox actions manually.

## 7. Limitations

- The evaluation uses only five synthetic scenarios.
- Semantic validation is heuristic, not proof of an attack.
- Negated or ambiguous authentication indicators remain a limitation.
- Retrieval relevance is not classification confidence.
- Graph synchronization is restricted to the local simulator.
- Simulator source and event prefixes are not authentication.
- Dedicated Neo4j read/write accounts remain a production requirement.
- Graph adapter unit tests use mocks and primarily cover writes.
- Sandbox execution does not create real external tickets.
- Resolved means workflow completion, not verified threat remediation.
- The full repository test suite was not rerun after all final changes.
