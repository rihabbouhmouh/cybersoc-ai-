# CyberSOC AI local stack

The base Compose file defines PostgreSQL, Neo4j, Qdrant, the model server and
MLflow. The observability overlay adds Grafana, Loki, Alloy and Prometheus.

## Run the frontend and backend

The application Compose file builds the React frontend and FastAPI backend as
separate services. The frontend's Nginx server proxies `/api/` requests to the
backend over the Compose network, so the browser uses the same origin for both.

Run from the repository root:

```bash
docker compose -f infra/compose.app.yaml up --build -d
```

Open the frontend at [localhost:8081](http://localhost:8081). The backend is
also available directly at [localhost:8000/docs](http://localhost:8000/docs).
The backend uses its default in-memory SQLite database and demo incident; data
is discarded when the backend container is recreated. This app-only Compose
file is separate from `infra/compose.yaml` and does not start the infrastructure
services.

All Compose files under `infra/` connect their containers to the external Docker
bridge network `cybersoc-shared`, allowing services to resolve each other by
Compose service name even when started from different files. Create it once
before starting any of these stacks:

```bash
docker network create cybersoc-shared
```

## Repository integration notes

Run commands below from the repository root. Copy `infra/.env.example` to
`infra/.env`, fill its private values, and never commit the resulting `.env`.

```powershell
docker compose --env-file infra/.env -f infra/compose.yaml config --quiet
docker compose --env-file infra/.env -f infra/compose.yaml up -d
```

**Existing Student 3 databases:** `compose.rag.yml` already publishes ports 6333,
7474 and 7687. Do not start the new Qdrant/Neo4j services on those same ports
while the old services run. The `cybersoc` project uses different named volumes;
starting it does not migrate the existing data. Keep the old volumes and agree
on a migration/re-ingestion plan before switching. Do not use `down -v`.

Python retrieval now accepts optional `QDRANT_API_KEY` from the private root
`.env`. Set it to the infrastructure instance's key when using that instance.
The original unauthenticated development instance still works with a blank key.
The new server is 1.15.5 while the pinned Python client is 1.12.x; test the actual
retrieval operations before any dependency upgrade, rather than changing the
client pin without model/index regression checks.

To start observability, use the files in their committed locations. Compose bind
paths in the overlay are relative to the first file (`infra/compose.yaml`):

```powershell
docker volume create project_grafana_data
docker compose --env-file infra/.env -f infra/compose.yaml -f infra/observability/compose.observability.yaml config --quiet
docker compose --env-file infra/.env -f infra/compose.yaml -f infra/observability/compose.observability.yaml up -d grafana loki alloy prometheus
```

The Grafana volume is external and must already exist; an existing volume can be
selected with `GRAFANA_DATA_VOLUME`. Alloy expects the Docker daemon's Linux
socket, including when Docker Desktop runs Linux containers. Windows host path
existence checks cannot validate that daemon-side socket. Model and monitoring
images/weights are downloaded on first startup. The model image is currently a
mutable tag, so serving reproducibility is not yet pinned.

The Wazuh deployment is separate. Its committed example uses default passwords
and exposes ports on all host interfaces. Student 1 must coordinate replacement
of credentials across Compose, indexer users and dashboard configuration before
shared deployment. Its certificate generation, image availability and actual
alert forwarding have not been validated by the retrieval integration checks.
It is not automatically started by the base stack or the retrieval checks.

## Original service guide (commands assume the infra directory)

| Service | Purpose | From the Docker host | From the Compose network |
| --- | --- | --- | --- |
| PostgreSQL | Stores incidents and application data | `localhost:5432` | `postgres:5432` |
| Neo4j | Stores relationships between alerts, IPs, and hosts | `bolt://localhost:7687` | `bolt://neo4j:7687` |
| Qdrant | Stores runbook embeddings for semantic search | `http://localhost:6333` | `http://qdrant:6333` |
| Model server | Serves Qwen3-1.7B Q4_K_M on CPU via llama.cpp | `http://localhost:8080/v1` | `http://model-server:8080/v1` |

## Start the stack

Install Docker with the Compose plugin. Set the required secrets in the repository-root `.env` file and keep it out of Git.

```bash
docker compose --env-file .env -f infra/compose.yaml up -d
docker compose --env-file .env -f infra/compose.yaml ps
docker compose --env-file .env -f infra/compose.yaml logs -f model-server
```

The first model startup downloads the weights from Hugging Face. Wait for the model to load before testing. The published ports are bound to localhost.

PostgreSQL uses `cybersoc` as both the database and username. Neo4j uses `neo4j` as the username, and its browser is at [localhost:7474](http://localhost:7474). Send the Qdrant key in the `api-key` HTTP header.

## Test Qwen

Open the chat UI at [localhost:8080](http://localhost:8080), or send a request from your terminal.

```bash
curl -fsS http://localhost:8080/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{
    "model": "qwen-soc-v1",
    "messages": [
      {
        "role": "user",
        "content": "Alert: 120 failed SSH logins from 203.0.113.10 against host-01 in five minutes. Return only JSON with classification and next_check. Keep both values short and omit shell commands. /no_think"
      }
    ],
    "temperature": 0,
    "max_tokens": 150
  }'
```

Read the reply in `choices[0].message.content`. Agent containers on the same Compose network use the base URL `http://model-server:8080/v1` and the model ID `qwen-soc-v1`.

## Stop the stack

```bash
docker compose --env-file .env -f infra/compose.yaml down
```

This preserves the database data and downloaded model in named volumes. Adding `-v` deletes those volumes.

## Grafana dashboards as files

Start Grafana with the dashboard mounts (the other services are not required to load the dashboards):

```bash
docker compose --env-file .env -f infra/compose.yaml -f infra/observability/compose.observability.yaml up -d --no-deps grafana
```

Open [Grafana](http://localhost:3000), sign in with your existing credentials
(`GRAFANA_ADMIN_PASSWORD` in the repository-root `.env` initializes a new installation), and open the
**CyberSOC** folder:

- **CyberSOC · Model Inference** — readiness, scrape status, generation speed,
  active/queued requests, model container CPU/memory, and recent model logs.
- **CyberSOC · Service Logs** — service dropdown, log rate by service, and a log
  view refreshed every 10 seconds. Use Explore → Live for streaming.

Dashboard JSON lives in `observability/monitoring/grafana/dashboards/`; the file provider is
`observability/monitoring/grafana/provisioning/dashboards/cybersoc.yaml`. Both directories are
mounted read-only with Fedora SELinux `:ro,Z`. UI saves are disabled. Edit and
commit the JSON in your Git checkout; Grafana polls it every 10 seconds. Keep
secrets in the repository-root `.env`, never in dashboard JSON. This workspace currently has no usable
Git metadata, so these files have not been committed here.

The existing `grafana_data:/var/lib/grafana` mount is retained. Its explicit name
defaults to the previously existing `project_grafana_data` volume, even when using
the `cybersoc` Compose project. On a new machine, first run
`docker volume create project_grafana_data`, or set `GRAFANA_DATA_VOLUME` in the repository-root `.env`
to an existing volume name. No Loki/Alloy volume definitions were changed.

### Metric sources

Prometheus is provisioned with UID `cybersoc-prometheus` and URL
`http://prometheus:9090`. Each dashboard also has a data source selector. Loki is selected by type too, preserving the existing
Loki provisioning. Until sources/exporters are configured, the affected panels
show no data or a data source error. Prometheus is included and model metrics are enabled. cAdvisor and an independent
HTTP readiness probe are not installed.

The queries expect:

- llama.cpp `/metrics` enabled with `--metrics`, scraped as `job="model-server"`.
  The metric names were observed on this model image: `llamacpp:predicted_tokens_seconds`,
  `llamacpp:requests_processing`, and `llamacpp:requests_deferred`.
- An independent `/health` HTTP probe exporting `probe_success` with
  `job="model-readiness", service="model-server"`. A successful metrics scrape
  (`up`) and model readiness are separate panels; no probe means unknown readiness.
- cAdvisor scraped as `job="cadvisor"`, exposing CPU and working-set metrics with
  `container_label_com_docker_compose_project="cybersoc"` and
  `container_label_com_docker_compose_service="model-server"`. These CPU/RAM panels
  are templates awaiting a working exporter on this host.
- Loki logs labeled `service` with `postgres`, `neo4j`, `qdrant`, or `model-server`;
  the existing Alloy config already produces these labels. Start Loki/Alloy via
  the existing observability Compose file when you want logs.

Generation speed is decode tokens/sec, not end-to-end throughput. Request latency
p50/p95 needs request duration histograms; time to first visible token needs client
stream timing; HTTP errors need request counters by status; truncated completions
need completion counters by finish reason. These panels are omitted until that
instrumentation exists. MLflow benchmark experiments are separate from these
continuous metrics. An error-only log panel is omitted because the four services
do not share a verified structured level field.

**CyberSOC · Investigations** is deferred until FastAPI/agents expose alert intake
counters, investigation duration histograms and failure counters, plus retrieval
latency histograms and error counters labeled by Neo4j/Qdrant backend.

`docker compose down` preserves named volumes. `docker compose down -v` deletes
Compose-managed named volumes, including application data; external volumes such
as the explicitly reused Grafana volume are excluded. Do not use `-v` for a normal
restart.

### Start Prometheus and provision its Grafana data source

```bash
docker compose --env-file .env -f infra/compose.yaml -f infra/observability/compose.observability.yaml up -d --no-deps model-server prometheus grafana
```

Prometheus keeps 15 days of metric history in `cybersoc_prometheus_data` and
scrapes itself and the model every 15 seconds. It is available inside the Compose
network only; Grafana accesses it at `http://prometheus:9090`.

The data source definition is JSON in
`observability/monitoring/grafana/provisioning/datasources/prometheus.json`. It is mounted
read-only as `prometheus.yaml` because Grafana discovers YAML provisioning files;
JSON is valid YAML. Restart Grafana after editing this data source definition.
The existing Loki data source remains the default. Model readiness and CPU/RAM
panels still require the separate exporters described above.
