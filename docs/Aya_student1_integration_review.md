# Student 1 infrastructure integration review

Reviewed the merged infrastructure MVP (`bcd8a39`, merge `8d32822`) against the
Student 3 retrieval baseline. This review does not certify the full SOC platform.

## Findings and fixes

| Finding | Result |
| --- | --- |
| Infrastructure Qdrant requires an API key; retrieval previously sent none | Both baseline retrieval and official staging now use a shared connection factory with optional private `QDRANT_API_KEY`. Blank keys preserve the existing local setup. |
| Observability mounts pointed at folders absent relative to the first Compose file | Corrected paths to `infra/observability/monitoring/...`. Merged Compose validation passes and all four repository mounts exist. |
| README referenced an overlay next to the base file, described four services, and included stale workspace notes | Corrected file paths/service count and added root-directory commands, environment template and migration notes. |
| Wazuh indexer URL contained literal quote characters in its environment value | Removed the literal quotes from the list-form environment assignment. |
| Existing local Neo4j/Qdrant ports overlap the new stack | Kept existing services/data intact; documented that the two stacks cannot bind the same ports concurrently. |
| New Compose project uses different named volumes | Documented that this is not an automatic data migration. Never remove the old volumes to resolve a port conflict. |

The base plus observability overlay defines nine services. Configuration checks
use dummy environment values and do not print private `.env` contents. Dashboard
JSON parses successfully. The Docker socket is a daemon-side bind, so local
Windows filesystem checks deliberately do not claim to validate it.

## Verified locally

The suite passed **214 tests**, including the live Neo4j integration checks and
cached pinned embedding integration check. JSON-schema export produced no shared
contract changes. These checks exercised the existing local databases, not a
fresh deployment of every infrastructure service.

After adding official graph staging, the final suite passed **220 tests** with
live graph and cached embedding checks enabled. Both main+observability and Wazuh
Compose configurations also pass `config --quiet`; Wazuh configuration parsing
does not validate its certificate files, credentials or running services.

API-key forwarding has separate tests for unset, blank, whitespace-only and
configured values. No key is added to requests/results, logs or source code;
the template contains no actual secret. The environment variable must match the
selected server's key. Container consumers use Docker service names, while the
current host Python process uses published localhost ports.

### Isolated new-Qdrant compatibility test

An ephemeral Qdrant 1.15.5 container on localhost:16333 used a disposable test key
and no existing database volumes. With the pinned qdrant-client 1.12.2:
unauthenticated access returned 401; authenticated ingestion of nine baseline
documents, filtered retrieval of T1110 and provenance validation passed. Official
staging ingestion of all 23 chunks also passed. The sanitized record is
`evaluation/results/student1_qdrant_compatibility.json`. This validates the used
operations only; it does not guarantee every feature across these versions.
The client warns about a key over HTTP: this isolated test used loopback only;
use TLS or an appropriately protected network for deployment. The test container
is stopped after validation, without affecting the existing databases.

## Still needs Student 1 validation

- Full startup and health checks for PostgreSQL, Qwen, MLflow, Grafana,
  Prometheus, Loki and Alloy; model metrics, logs and Grafana datasource behavior
  cannot be established by parsing Compose or dashboard JSON alone.
- Qwen image/model revision pinning, resource limits and actual serving metrics.
  The current mutable image tag does not freeze the serving environment.
- Wazuh certificate generation, replacement of example credentials consistently
  across Compose/indexer/dashboard configuration, and intended network exposure.
  Its published ports currently bind all interfaces. Wazuh was not started by
  this review and real alert forwarding remains untested.
- Actual Neo4j least privilege, authorization for incident access and managed
  secret handling. A private `.env` and logical namespace do not implement these.
- An explicit database migration/re-ingestion plan. Do not select Student 3's
  official staging collection with the legacy retrieval implementation.

## Team notification

Student 1: integration fixes touch your Compose mount paths, environment example,
README and one Wazuh URL assignment. Please review these changes before adopting
the stack. Student 3's Python clients now accept the infrastructure Qdrant key.
Shared API routes, request/result schemas and canonical incident ownership are
unchanged. Further official ATT&CK graph/runtime migration is still separate.
