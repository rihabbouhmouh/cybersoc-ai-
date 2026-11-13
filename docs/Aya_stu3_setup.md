# Student 3 setup and integration checkpoint

This is an environment and contract baseline, not a finished retrieval platform.
The supplied architecture agreement is reference material and describes itself as
proposed. Team review still needs to freeze the contracts.

## Verified on this machine

- Python 3.11.17 and `.venv` were created; `.env` was copied and is git-ignored.
- Python syntax compilation and `git diff --check` passed.
- The environment now supports the baseline: the developer reported 11 contract
  tests passed in 0.36 seconds, successful JSON Schema export, and FastAPI startup.
- Swagger UI `/docs` and `/openapi.json` returned HTTP 200. This does not verify
  database connectivity or retrieval quality.
- The developer subsequently started both services: Neo4j returned 1 for
  `RETURN 1 AS connection_test`, and Qdrant returned status `ok` with no collections.
- See [Vector-RAG setup](Aya_vector_rag.md) for the next ingestion/search milestone.

## Windows setup

From the repository root, using uv and Python 3.11:

```powershell
uv venv --python 3.11 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-rag.txt
Copy-Item .env.example .env
```

If uv stalls or this network reports a certificate-chain error, use pip with
Windows' trusted certificate store (keep certificate verification enabled):

```powershell
.\.venv\Scripts\python.exe -m ensurepip --upgrade
.\.venv\Scripts\python.exe -m pip install --use-feature=truststore -r requirements-rag.txt
```

A public Windows CA bundle was also generated locally at
`.cache/windows-ca.pem` (ignored by git). On this machine another verified-TLS
option is `python -m pip install --cert .cache/windows-ca.pem -r requirements-rag.txt`
using the virtual environment's Python. It also stalled during this setup; use a
working network or your organization's approved certificate configuration.

Set a unique local `NEO4J_PASSWORD` in `.env` (at least eight characters).
Never commit `.env`. Select `.venv\Scripts\python.exe` in your IDE.
Activation is optional; these commands work without changing execution policy:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1
```

The existing backend exposes `/`, `/health`, and `/docs`. Retrieval has no HTTP
route yet. The isolated requirements omit the heavyweight training packages;
the shared `requirements.txt` is unchanged. Optional embedding dependencies are
listed separately in `requirements-vector.txt`.

Start Docker Desktop in Linux-container mode, then:

```powershell
docker compose -f compose.rag.yml config --quiet
docker compose -f compose.rag.yml up -d
docker compose -f compose.rag.yml ps
Invoke-RestMethod http://localhost:6333/collections
```

Neo4j Browser: http://localhost:7474, Bolt: bolt://localhost:7687, user `neo4j`.
These containers bind to localhost and persist to named volumes. Qdrant is for
local development only; it has no authentication configured. Stop with
`docker compose -f compose.rag.yml down`; do not add `-v` unless deleting data
is intentional. Container versions are a local baseline, not a production
security approval. Student 1 should select and pin deployment images/digests.

## Current callable boundary

```python
from rag.contracts import RetrievalRequest
from rag.service import retrieve

request = RetrievalRequest(
    correlation_id="corr-7c1", request_id="ret-001", incident_id="inc-001",
    query="SSH brute force mitigation", mode="no_rag", top_k=5,
)
result = retrieve(request)
payload = result.model_dump(mode="json", exclude_unset=True)
```

`no_rag` returns empty evidence without accessing a model or database.
`vector` now has an optional Qdrant adapter; see [Vector-RAG setup](Aya_vector_rag.md).
`graph` now has a Neo4j adapter; see [Graph-RAG setup](Aya_graph_rag.md).
`hybrid` now combines vector and graph evidence; see [Hybrid-RAG setup](Aya_hybrid_rag.md).
Callers must handle that error; empty evidence must not imply successful retrieval
when a dependency failed. IDs and optional trace IDs are propagated.

## Notify the team before adopting these proposals

Send this note yourself; no team message has been sent by this setup:

> Student 3 setup is ready for review. The repository README roles differ from
> the architecture agreement: I am following Student 3 = RAG/Graph/Threat Intel.
> The repo lists Chroma, while the agreement specifies Qdrant; I added isolated
> Student 3 requirements and compose.rag.yml without changing shared deployment.
> Please review rag/contracts.py and contracts/examples/retrieval_result.json.
> Section 6.4 combines request and result; proposal: request = existing outer
> fields without result, response = same fields plus result.evidence. No new
> public API route. Proposed retrieval modes: no_rag/vector/graph/hybrid.
> Investigation mode hybrid_rag is a different boundary; Student 2 must map it
> explicitly to hybrid. Please confirm all four mappings before integration.
> Proposed validation: top_k 1–50, score 0–1, UTC timestamps, optional trace_id,
> reject unknown input fields. Score is a ranking value, not probability of truth.
> Students 2/4: agree timeout/error envelope and whether filters/provenance/
> quality metadata need optional v1 fields. Student 1: review service versions,
> ports, credentials, and merge deployment. Student 5: agree embedding model,
> dimensions, dataset split, and metric definitions.

The existing example remains compatible; proposed constraints and mode names
are not claimed to be agreed. A reviewed contract PR must include JSON Schemas,
examples, tests and any affected OpenAPI/types. No shared public API, event,
incident payload, role assignment, or root dependency was modified here.

## Implementation sequence after contract review

1. Generate shared JSON Schemas from accepted Pydantic models. Add typed filters,
   provenance (source URL/version/hash, ingestion time), quality and error models
   through the team contract process. Decide tenancy before ingesting SOC logs.
2. Agree a pinned embedding model/dimensions with Student 5. Implement vetted,
   reviewed MITRE/CVE ingestion with stable source IDs, content hashes, size/type
   limits, sanitization, quarantine and deduplication. Pattern detection alone
   cannot establish that documents are safe. Retrieved content stays untrusted.
3. Implement Qdrant ingestion/search and a versioned Neo4j schema for IP, Host,
   User, Alert, CVE and Technique. Confirm relationship directions and identifiers
   before migrations; use reviewed parameterized query templates and read-only
   runtime credentials, never model-generated Cypher.
4. Add graph/vector adapters, hybrid rank fusion, bounded deadlines, explicit
   partial/failure outcomes, filters and tool wrappers. Threat intelligence uses
   fixed vetted providers with egress/SSRF controls, limits and no arbitrary URLs.
5. Evaluate all four modes on the same labeled incident set with Recall@k, MRR,
   citation-supported faithfulness and latency p50/p95. Preserve held-out data,
   dataset/model/index versions and hardware. Do not report mock results as
   measured retrieval performance.
6. Integrate with Student 2's tools and Student 4's evidence endpoint; test valid,
   invalid, timeout, unavailable-service and injection cases together. Retrieval
   never proposes approval identity or executes response actions.

Target: 1 January 2027. Keep experimental comparison separate from the core
end-to-end demo so incomplete experiments do not block team integration.

## Setup references

- uv Python/environment setup: https://docs.astral.sh/uv/guides/install-python/
- Qdrant local service: https://qdrant.tech/documentation/quickstart/
- Neo4j Docker/authentication: https://neo4j.com/docs/operations-manual/current/docker/introduction/
