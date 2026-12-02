# Shared contracts (schema_version 1.0)

Owner: Student 4. Source: the Team Architecture and Integration Agreement, sections 6 to 8.

- `models.py`: Pydantic models, the source of truth. `Evidence` is NOT defined here: it is imported from
  Student 3's `rag/contracts.py` (one source of truth; a copy drifted and broke CI).
- `events.py`: typed payload per live-event type, the WebSocket subscribe message and control messages.
- `hashing.py`: `compute_proposal_hash()`, binds an approval to the exact action and parameters.
- `export_schemas.py`: writes `jsonschema/*.json` from the models.
- `examples/`: valid payloads (from the agreement). `examples/invalid/`: payloads that must be rejected.
  Invalid file names are `<model_file>__<reason>.json`.
- Tests: `tests/test_api_contracts.py`.

## Commands (repository root, virtual environment active)

    python -m contracts.export_schemas     # regenerate JSON Schema files
    python -m pytest -q                    # run all tests

## Changing a contract

One PR must update: the model, `jsonschema/`, `examples/` (valid and invalid), the tests,
and the OpenAPI file. Additive optional fields are allowed in v1. Anything else needs /api/v2.

## Proposals that need a team decision (marked PROPOSAL in models.py)

1. Investigation modes: no_rag, vector_rag, graph_rag, hybrid_rag (retrieval modes differ: no_rag, vector, graph, hybrid).
2. Action allowlist and parameter limits: block_ip_temporarily (1 to 1440 min), isolate_host,
   disable_account, create_ticket, add_to_watchlist (1 to 90 days).
3. Proposal hash rule (see `hashing.py`) and the optional `proposal_hash` field on ActionProposal, set by the backend.
4. An action proposal must cite at least one evidence id.
5. InvestigationResult findings are mandatory only when status is completed.
6. Error code list, WebSocket `sequence` per incident, untyped WebSocket payloads for now.
7. AlertEvent: source_ip, target_host_id and summary are optional (null means unknown).
