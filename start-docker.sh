#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
ENV_FILE="$ROOT_DIR/.env"
WAZUH_DIR="$ROOT_DIR/infra/wazuh"
WAZUH_COMPOSE="$WAZUH_DIR/docker-compose.yml"
WAZUH_CERTS_COMPOSE="$WAZUH_DIR/generate-indexer-certs.yml"
OBSERVABILITY_COMPOSE="$ROOT_DIR/infra/observability/compose.observability.yaml"
CORE_COMPOSE="$ROOT_DIR/infra/compose.yaml"
RAG_COMPOSE="$ROOT_DIR/infra/services/rag.compose.yaml"

fail() {
  printf 'Error: %s\n' "$*" >&2
  exit 1
}

for command in docker python3; do
  command -v "$command" >/dev/null 2>&1 || fail "Required command not found: $command"
done

[[ -f "$ENV_FILE" ]] || fail "Missing repository-root .env file: $ENV_FILE"
docker compose version >/dev/null 2>&1 || fail "Docker Compose plugin is unavailable"
docker info >/dev/null 2>&1 || fail "Docker daemon is unavailable"

if [[ "$(uname -s)" == "Linux" ]]; then
  map_count="$(sysctl -n vm.max_map_count 2>/dev/null)" ||
    fail "Cannot read vm.max_map_count; Wazuh requires it to be at least 262144"
  (( map_count >= 262144 )) ||
    fail "Wazuh requires vm.max_map_count >= 262144 (current: $map_count). Set it on the Docker host, then rerun."
else
  printf 'Warning: verify vm.max_map_count >= 262144 in the Docker host/VM for Wazuh.\n' >&2
fi

wazuh_compose() {
  docker compose \
    --env-file "$ENV_FILE" \
    --project-directory "$WAZUH_DIR" \
    -f "$1" \
    "${@:2}"
}

printf '\n==> Starting Wazuh\n'
certificate_dir="$WAZUH_DIR/config/wazuh_indexer_ssl_certs"
required_certificates=(
  root-ca.pem
  admin.pem
  admin-key.pem
  wazuh.indexer.pem
  wazuh.indexer-key.pem
  wazuh.manager.pem
  wazuh.manager-key.pem
  wazuh.dashboard.pem
  wazuh.dashboard-key.pem
)
certificates_ready=true
for certificate in "${required_certificates[@]}"; do
  if [[ ! -s "$certificate_dir/$certificate" ]]; then
    certificates_ready=false
    break
  fi
done

if [[ "$certificates_ready" != true ]]; then
  printf 'Generating Wazuh certificates...\n'
  wazuh_compose "$WAZUH_CERTS_COMPOSE" run --rm generator
fi
wazuh_compose "$WAZUH_COMPOSE" up -d

printf '\n==> Starting observability\n'
compose_files=(
  --env-file "$ENV_FILE"
  -f "$OBSERVABILITY_COMPOSE"
  -f "$CORE_COMPOSE"
)

grafana_volume="$(
  docker compose "${compose_files[@]}" config --format json |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["volumes"]["grafana_data"]["name"])'
)" || fail "Could not resolve the configured Grafana data volume"
if ! docker volume inspect "$grafana_volume" >/dev/null 2>&1; then
  printf 'Creating Grafana data volume: %s\n' "$grafana_volume"
  docker volume create "$grafana_volume" >/dev/null
fi

docker compose "${compose_files[@]}" up -d grafana loki alloy prometheus

printf '\n==> Starting core services\n'
docker compose "${compose_files[@]}" up -d

printf '\n==> Building RAG image from the services Compose file\n'
docker compose "${compose_files[@]}" -f "$RAG_COMPOSE" build rag

printf '\nStartup complete. The RAG image is a one-shot CLI, not a long-running API container.\n'
printf 'Run a RAG command separately with:\n'
printf '  docker compose --env-file .env -f infra/observability/compose.observability.yaml -f infra/compose.yaml -f infra/services/rag.compose.yaml run --rm rag <command>\n'
