# CyberSOC AI local stack

Docker Compose runs four services for local development.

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

Dashboard JSON lives in `monitoring/grafana/dashboards/`; the file provider is
`monitoring/grafana/provisioning/dashboards/cybersoc.yaml`. Both directories are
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
`monitoring/grafana/provisioning/datasources/prometheus.json`. It is mounted
read-only as `prometheus.yaml` because Grafana discovers YAML provisioning files;
JSON is valid YAML. Restart Grafana after editing this data source definition.
The existing Loki data source remains the default. Model readiness and CPU/RAM
panels still require the separate exporters described above.
