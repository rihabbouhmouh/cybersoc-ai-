# CyberSOC AI

CyberSOC AI is a Security Operations Center prototype for investigating alerts and reviewing suggested responses. An analyst can open an incident, follow an investigation live, inspect evidence, and approve or reject a proposed action. **All response actions are simulated.** An approved IP block, for example, produces a database record without changing a firewall.
By:
- Saber Ben hamda(Student1)
- Rihab Bouhmouch (Student2)
- Aya zoujari idrissi (Student3)
- Hafsa Elhouaoui (Student4)
- Clervil Adonaï (student5)

[Local demo](#local-demo) · [Architecture](#architecture) · [LangGraph](#langgraph-investigations) · [Infrastructure](#infrastructure) · [API](#api-and-live-updates) · [Tests](#development-and-tests)

![Security overview with 30 days of incident activity, severity distribution and pending reviews](assets/security-overview.jpeg)

## Local demo

Use Python 3.11, Node.js 22.12+ and pnpm. Run the commands from the repository root in separate terminals. The default configuration uses a mock investigation runner and an in-memory SQLite database. You can exercise the analyst workflow without Docker, model weights or external data services.

### 1. Start the API

For a disposable demo, leave `DATABASE_URL`, `RUNNER` and `SEED_DEMO` unset in both the shell and `backend/.env`. The following commands use a POSIX shell.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt -r requirements-rag.txt requests
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Check [API health](http://127.0.0.1:8000/api/v1/health) and [interactive API docs](http://127.0.0.1:8000/docs). The API migrates the in-memory database and seeds incident `inc-001` with a pending proposal. Restarting the process resets this data.

### 2. Open the dashboard

```bash
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

Open [localhost:5173](http://localhost:5173) and sign in with the local demo account `analyst-01` / `analyst-dev-pass`. Open `inc-001` to inspect the proposal. The graph view can be unavailable when Neo4j or incident graph data is absent.

### 3. Investigate a fresh alert

```bash
source .venv/bin/activate
python scripts/alert_simulator.py --list
python scripts/alert_simulator.py --scenario ssh_brute_force
```

Open **Incidents** and refresh the list. Search for **Repeated SSH failures** and select the new incident.

![Incident list with search, status and severity filters and several repeated SSH failure alerts](assets/incident-list.jpeg)

Start an investigation. The **Live activity** panel shows when the job enters the queue, starts running and completes triage.

![High-severity SSH incident under investigation with triage completed in the live timeline](assets/ssh-investigation-live.jpeg)

Inspect the findings and evidence, then complete any required review. Approve the proposed action to run the simulation, or reject it to stop there. In the example below, an admin reviewed a suspected brute-force incident and approved a **Create ticket** action. The sandbox recorded a successful result.

![Reviewed investigation with five evidence items, admin approval and successful simulated ticket creation](assets/sandbox-ticket-approval.jpeg)

> Keep this demo on a trusted local machine. The migrations create development accounts, the default JWT signing secret is public, and alert intake accepts unauthenticated submissions. Before exposing the API, replace the demo credentials and `JWT_SECRET`, protect intake with sender authentication, and configure TLS.

## Architecture

```mermaid
flowchart LR
    Sim[Alert simulator] -->|AlertEvent| API[FastAPI]
    W[Wazuh] -.->|Requires forwarding adapter| API
    UI[React dashboard] -->|REST| API
    API -->|WebSocket events| UI
    API <--> DB[(SQLite or PostgreSQL)]
    API --> Jobs[In-process job workers]
    Jobs --> Mock[Mock runner by default]
    Jobs --> LG[Optional LangGraph runner]
    LG --> Tools[Retrieval and CVE tools]
    Tools --> Q[(Qdrant)]
    Tools --> N[(Neo4j)]
    LG -.->|Optional classification| M[llama.cpp / Qwen]
    API -->|Analyst decision| Gate[Approval checks]
    Gate -->|Approved| Sandbox[Simulated action]
    Sandbox --> DB
```

The [backend](backend/app.py) owns incident state, job scheduling, events and decisions. Both runners return results through the [same interface](backend/runner.py). The backend checks incident and job IDs, evidence references and proposal consistency before saving results. The [dashboard](frontend/README.md) also exposes notifications, statistics, PDF reports and evaluation results.

### How approval works

```mermaid
sequenceDiagram
    actor Analyst
    participant API as FastAPI
    participant Gate as Decision gate
    participant DB as Database
    participant Sandbox
    Analyst->>API: Fetch proposal and hash
    Analyst->>API: Submit decision with decision ID and hash
    API->>Gate: Check authenticated identity and role
    Gate->>DB: Lock proposal and check prior decisions
    alt Identical decision replay
        Gate-->>API: Return stored decision
    else Invalid, expired, conflicting or missing required review
        Gate-->>API: Refuse request
    else Valid rejection
        Gate->>DB: Record rejection
    else Valid approval
        Gate->>DB: Record approval
        API->>Sandbox: Schedule simulation
        Sandbox-->>API: Return simulated outcome
        API->>DB: Persist execution result
    end
    Analyst->>API: Read action status
```

Only analysts and admins can decide. The [gate](backend/gate.py) binds the decision to the exact proposal hash. A flagged investigation requires review before approval, while rejection remains available. The [sandbox](backend/sandbox.py) has fixed adapters for temporary IP blocks, host isolation, account disabling, ticket creation and watchlist additions.

## LangGraph investigations

The [graph](agents/graph.py) routes by severity. The [runner](agents/langgraph_runner.py) adapts its final state into the API contract.

```mermaid
flowchart TD
    T[Triage] -->|Informational or low| Stop[End after triage]
    T -->|Medium, high or critical| C{Qwen enabled?}
    C -->|Yes| Q[Classify alert]
    C -->|No| I[Investigate]
    Q --> I
    I -->|Failed| F[Stop without proposals]
    I -->|Succeeded| R[Response agent]
    R --> P[Return proposals or request review]
```

| Investigation mode | Evidence source |
| --- | --- |
| `no_rag` | Baseline without retrieval |
| `vector_rag` | [Embedding search in Qdrant](docs/Aya_vector_rag.md) |
| `graph_rag` | [Graph queries in Neo4j](docs/Aya_graph_rag.md) |
| `hybrid_rag` | [Rank fusion across both sources](docs/Aya_hybrid_rag.md) |

The [investigation agent](agents/investigation.py) can also look up CVEs offline. For retrieval-backed runs, prepare the indexes using the linked guides. Vector search has [additional dependencies](requirements-vector.txt). The dashboard requests `hybrid_rag`. Use the API to select another mode. The server configuration determines which runner handles the request.

To try Qwen classification, start the model server described below, stop the demo API, then run in the activated Python environment from the repository root.

```bash
python -m pip install langgraph
export RUNNER=agents.langgraph_runner:LangGraphRunner
export CYBERSOC_ENABLE_QWEN=true
export QWEN_MODEL_URL=http://127.0.0.1:8080/v1/chat/completions
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

To isolate classification, submit `{"mode":"no_rag"}` to the investigation endpoint for a high-severity incident using the interactive API docs. Supply a fresh `Idempotency-Key` such as `demo-run-001`. Qwen results are provisional and carry no verified confidence. With Qwen disabled, successful investigations require an injected metadata provider. The default runner constructor supplies none. The adapter also treats a triage-only exit as a failed job. See the [runner tests](tests/test_student2_langgraph_runner.py) and [validation report](docs/student2_validation_report.md).

## Infrastructure

The root `docker-compose.yml` declares an empty service set. Use the files under [infra/](infra/README.md) with Docker Compose v2. The root `.env` supplies Compose variables. The local API reads `backend/.env` separately.

```bash
# Preserve any existing configuration
test -f .env || cp .env.example .env
```

Set `POSTGRES_PASSWORD`, `NEO4J_PASSWORD` and `QDRANT_API_KEY` in `.env` before running Compose. The core file requires all three even when selecting one service.

```bash
docker compose --env-file .env -f infra/compose.yaml config --services
docker compose --env-file .env -f infra/compose.yaml up -d model-server
curl -fsS http://127.0.0.1:8080/v1/models
```

Allow time for the initial model download. [Core Compose](infra/compose.yaml) configures llama.cpp with Qwen3-1.7B GGUF Q4_K_M, alias `qwen-soc-v1`, a 2,048-token context and one parallel slot.

| Service | Local port | Purpose |
| --- | --- | --- |
| PostgreSQL 17 | 5432 | Persistent application data |
| Neo4j | 7474 / 7687 | Browser and Bolt graph access |
| Qdrant | 6333 | Vector search |
| llama.cpp | 8080 | OpenAI-compatible model endpoint |
| MLflow | 5000 | Experiment tracking and artifacts |

**Persistent API.** Start PostgreSQL with `docker compose --env-file .env -f infra/compose.yaml up -d postgres`. Once healthy, set `DATABASE_URL` in `backend/.env` to `postgresql+psycopg://cybersoc:<url-encoded-password>@127.0.0.1:5432/cybersoc`, replacing the placeholder. Run the following in the activated environment, then restart the API.

```bash
alembic -c backend/alembic.ini upgrade head
python -m backend.db.seed  # optional demo incident
```

**Full lab.** [start-docker.sh](start-docker.sh) checks Docker and Python, generates missing [Wazuh certificates](infra/wazuh/README.md), starts Wazuh, Grafana, Loki, Alloy, Prometheus and core services, then builds the one-shot RAG CLI. Review the remaining [.env settings](.env.example) first. Linux requires `vm.max_map_count >= 262144`. The script leaves API and frontend startup separate. Wazuh deployment alone does not forward alerts into the API.

**Application containers.** [compose.app.yaml](infra/compose.app.yaml) defines ports 8000 and 8081 for the API and UI. The [backend image](backend/Dockerfile) currently omits `knowledge_graph/`, which [API models](backend/api/models.py) import at startup. It also omits `agents/`. Use the local application commands above until the image includes the required packages.

## API and live updates

All paths below use the `/api/v1` prefix. See [OpenAPI](contracts/openapi.json), [Pydantic models](contracts/models.py), [JSON schemas](contracts/jsonschema/) and [example payloads](contracts/examples/).

| Operation | Endpoint |
| --- | --- |
| Obtain a bearer token | `POST /auth/login` |
| Submit an alert and receive alert and incident IDs | `POST /alerts` |
| Browse incidents and inspect one | `GET /incidents`, `GET /incidents/{id}` |
| Queue an investigation with an `Idempotency-Key` of 8–200 characters | `POST /incidents/{id}/investigations` |
| Poll a job or record review | `GET /investigations/{job_id}`, `POST /investigations/{job_id}/review` |
| Inspect evidence, graph or proposals | `GET /incidents/{id}/evidence`, `/graph`, `/actions` under the same incident |
| Decide and track an action | `POST /actions/{id}/decisions`, `GET /actions/{id}` |
| Request a WebSocket ticket and connect | `POST /ws/tickets`, `WS /ws/incidents` |
| Recover incident history | `GET /incidents/{id}/events` |

Run a single API process. [Investigation workers](backend/jobs.py) live in that process. With persistent storage, interrupted jobs are marked failed on restart. Numbered incident events let clients catch up after disconnects. See the [event contracts](contracts/events.py) and [WebSocket handler](backend/api/ws.py).

## Development and tests

From the root with the demo environment active, install LangGraph for the agent tests. The [CI workflows](.github/workflows/) contain the full backend, agent and offline retrieval checks.

```bash
python -m pip install langgraph
python -m pytest -q tests/test_api_contracts.py tests/test_api_v1.py tests/test_live.py
python -m pytest -q tests/test_agents_workflow.py tests/test_student2_langgraph_runner.py
python -m pytest -q -c pytest-student3.ini
cd frontend
pnpm typecheck
pnpm test
pnpm build
```

After API changes, run `python -m backend.export_openapi` from the root and `pnpm gen:api` in `frontend/`. Keep the generated types, examples and tests in sync. For evaluation work, start with the [evaluation scripts](evaluation/), [datasets](datasets/) and [reviewed evaluation guide](docs/Aya_reviewed_evaluation_runner.md).

<details>
<summary>Retrieval, knowledge graph and evaluation documentation index</summary>

Start here for Student 3: [current implementation/acceptance report](docs/Aya_student3_current_status.md)
and [review order and owner handoff](docs/Aya_student3_handoff.md).
The [authored-corpus baseline report](docs/Aya_student3_report.md) and
[baseline demo](docs/Aya_integration_demo.md) remain historical references.

Student 3: see [environment setup and integration review notes](docs/Aya_stu3_setup.md).
Vector retrieval: [ingestion, queries and smoke evaluation](docs/Aya_vector_rag.md).
Graph retrieval: [proposed schema, ingestion and verification](docs/Aya_graph_rag.md).
Hybrid retrieval: [rank fusion, failure behavior and comparison](docs/Aya_hybrid_rag.md).
Student 3 handoff: [RAG/KG tool contracts](docs/Aya_tools_handoff.md) and
[progress and remaining work](docs/Aya_progress.md).
Ingestion safety: [review manifest and index consistency](docs/Aya_ingestion_review.md).
Threat intelligence: [offline/live CVE enrichment tool](docs/Aya_threat_intelligence.md).
Contract proposal: [optional source filters and provenance](docs/Aya_filter_provenance_contract.md).
Evaluation: [negative/adversarial retrieval cases and grounding review](docs/Aya_robustness_grounding.md).
Reproducibility: [pinned embedding artifacts and runtime](docs/Aya_embedding_lock.md).
Operations: [Student 3 status checks and local tool telemetry](docs/Aya_tool_operations.md).
Experiment: [vector abstention calibration/validation study](docs/Aya_abstention_study.md).
Knowledge intake: [private candidate staging and review workflow](docs/Aya_candidate_intake.md).
Automated checks: [Student 3 offline CI and schema drift checks](docs/Aya_ci_checks.md).
Integration diagnostics: [synthetic evidence, status and agent handoff checks](docs/Aya_integration_checks.md).
Tool performance: [repeated retrieval boundary timing](docs/Aya_tool_latency.md).
Evaluation data: [candidate checks and independent review](docs/Aya_evaluation_data_review.md).
Official knowledge: [pinned MITRE ATT&CK import and migration notes](docs/Aya_official_attack_import.md).
Team integration: [Student 1 infrastructure review](docs/Aya_student1_integration_review.md).
Official retrieval: [opt-in preview and provenance contract notice](docs/Aya_official_retrieval_preview.md).
Graph matching: [official-source lexical anchors and limits](docs/Aya_official_graph_matching.md).
Malware knowledge: [official ATT&CK USES relationships](docs/Aya_official_malware_graph.md).
Malware retrieval: [opt-in graph/hybrid integration and contract notice](docs/Aya_malware_aware_retrieval.md).
Embedding safety: [query/document token limits](docs/Aya_embedding_token_limits.md).
Weakness knowledge: [official CWE subset and graph](docs/Aya_official_cwe_import.md).
Vulnerability knowledge: [official CVE records and attributed CWE links](docs/Aya_official_cve_cwe_links.md).
Incident visualization: [proposed graph view adapter for Student 4](docs/Aya_incident_graph_view.md).
Vulnerability retrieval: [explicit CVE/CWE graph preview and contract notice](docs/Aya_vulnerability_graph_retrieval.md).
Final evaluation preparation: [frozen-dataset runner and review boundary](docs/Aya_reviewed_evaluation_runner.md).
Model-answer evaluation: [private capture and claim review](docs/Aya_model_answer_evaluation.md).
Student 3 readiness: [independent work and remaining team inputs](docs/Aya_independent_work_complete.md).
Current integration status (3 December): [real-service checks, results and team handoff](docs/Aya_final_integration.md).
Canonical incident graph: [authorized ingestion and Student 4 wiring](docs/Aya_canonical_incidents.md).

</details>
