# Backend (Student 4)

FastAPI + SQLAlchemy + Alembic. Contracts live in `../contracts`.

## Try it without any database (30 seconds)

    uvicorn backend.main:app --reload

With no `DATABASE_URL` the app uses a throw-away in-memory database with a demo incident (`inc-001`).
Open http://127.0.0.1:8000/docs. Everything is lost when the server stops.

## Real use: PostgreSQL

1. Start PostgreSQL (Docker container `soc-pg`, see the progress notes) and put this in `backend/.env`
   (copy `backend/.env.example`; the real `.env` is never committed):

        DATABASE_URL=postgresql+psycopg://soc:dev_password@localhost:5432/soc

   **Port.** The examples use PostgreSQL's usual port 5432. If another PostgreSQL already runs on 5432
   (common on Windows), start the container on another host port and use that port everywhere. On this project's
   development machine the Docker container `soc-pg` is published on **5433**:

        docker run -d --name soc-pg -p 127.0.0.1:5433:5432 -e POSTGRES_USER=soc -e POSTGRES_PASSWORD=dev_password `
            -e POSTGRES_DB=soc -v soc_pgdata:/var/lib/postgresql/data postgres:16
        # backend/.env
        DATABASE_URL=postgresql+psycopg://soc:dev_password@127.0.0.1:5433/soc
        # tests
        $env:TEST_DATABASE_URL = "postgresql+psycopg://soc:dev_password@127.0.0.1:5433/soc_test"

   The symptom of a wrong port is not always "connection refused": a different PostgreSQL on that port answers
   "password authentication failed". The error message now says to check that the port belongs to the server you expect.
   Check what listens where with `docker ps` (column PORTS) and `netstat -ano | findstr :5432`.

2. Create the tables, once, and again after every new migration:

        alembic -c backend/alembic.ini upgrade head

3. Optional demo data (safe to run twice):

        python -m backend.db.seed

4. Start the server: `uvicorn backend.main:app --reload`.
   If the database is not migrated the server stops at once and prints the command above.

Data now survives restarts. A seeded action expires after 24 hours and the database keeps it frozen:
start an investigation on any incident to get a fresh action.

## Investigations run in the background, with live events

`POST /api/v1/incidents/{id}/investigations` answers **202 "queued"** at once. A worker thread runs the
runner (`backend/runner.py`; the mock for now, Student 2's agents later) and every change becomes an event:

    investigation.queued, incident.status_changed, investigation.started,
    investigation.agent_step.completed (one per agent step), investigation.completed | investigation.failed,
    incident.status_changed, and later action.decision.recorded

Events are stored (append-only, numbered 1, 2, 3 per incident), so a page that reconnects catches up.
Failures: a runner error or a timeout marks the job `failed` with a fixed reason (`runner_error`, `timeout`),
never the error text. After a server restart, jobs that never finished are marked `failed` ("interrupted").
Jobs live in the server process: run one server process, not several workers.

For a runner: implement `run(request, alerts, now, emit)`, call `emit(agent, message)` after each step,
return a `RunOutcome`. It must finish within `JOB_TIMEOUT_SECONDS` and must never execute actions.

**Choosing the runner.** `RUNNER` in `backend/.env` (empty or `mock` = the built-in mock; or `package.module:Name`,
for example `RUNNER=agents.runner:LangGraphRunner`). `Name` is a class (created with no arguments), a function that
returns a runner, or an object with `run()`. A runner that cannot be imported, cannot be created, or whose `run()` does
not take `(request, alerts, now, emit)` stops the server at start-up with a message (`backend/runner_loader.py`).
This setting runs code: it comes from the server's own configuration, never from a request.

**What is checked on a runner's output** (`check_outcome` in `backend/runner.py`, applied in `store.complete_job`):
the result belongs to this job and incident and has a final status; evidence ids are unique and every id cited by the
result or a proposal exists; every proposal belongs to this incident and is listed by the result; `approval_required` is
forced to `true` and `status` to `pending_approval` (a correction is audited as `investigation.runner_output_corrected`).
Output that fails a check stores nothing and fails the job with the fixed reason `runner_error`; the details (ids, never
model text) go to the server log. A result whose status is `failed` or `cancelled` fails the incident, emits
`investigation.failed`, and stores no proposals (an unfinished investigation must not leave actions to approve).

**Evidence** is unique per incident (migration 0003), not globally: the same source passage has the same id in
every incident. Storing it again in the same incident does nothing and keeps the first copy.

### WebSocket (agreement section 7.1)

    POST /api/v1/ws/tickets                      -> {"ticket": "...", "expires_in_seconds": 30}
    WSS  /api/v1/ws/incidents?token=<ticket>     one-use ticket, valid 30 seconds
    client -> {"action": "subscribe", "incident_id": "inc-001", "last_sequence": 12}
    server -> {"kind": "subscribed", ...}, then the events after 12, then new ones as they happen
    client -> {"action": "unsubscribe", "incident_id": "inc-001"}

Only the hash of a ticket is stored. The page's `Origin` must match (or be listed in `ALLOWED_ORIGINS`), so a page
from another site cannot open a socket. Close codes: 1008 origin refused, 4401 ticket missing, wrong, used or
expired, 1003 not text, 1009 message too large. Also `GET /api/v1/incidents/{id}/events?after_sequence=N` returns
the same events as normal JSON. Events are notifications: after a gap, read the REST routes to reconcile.
Note: the ticket is in the address, so it can appear in server access logs. It is useless after one use.

### Authentication (Step 8, agreement section 5: "bearer JWT or session-based identity")

    POST /api/v1/auth/login  {"username": "...", "password": "..."}
         -> {"access_token": "...", "token_type": "bearer", "expires_in_seconds": 28800,
             "user_id": "analyst-01", "role": "analyst"}
    GET  /api/v1/auth/me     Authorization: Bearer <token>   -> {"user_id": "...", "role": "..."}

Every route except `POST /alerts` (the Wazuh webhook / alert simulator -- a different actor, its own
authentication is out of scope here) and `GET /health` requires `Authorization: Bearer <token>`.

The token is a JWT signed with `JWT_SECRET` and carries only the user id (`sub`) -- **never the
role**. `get_current_user()` re-reads the role (and whether the account is still active) from the
`users` table on every single request, so promoting, demoting or deactivating a user takes effect
on their very next call, not on their next login. Passwords are hashed with bcrypt.

Migration `0005` creates the `users` table and seeds three dev/demo accounts (local development and
tests only -- rotate or disable them before any real deployment):

| username     | password            | role    |
|--------------|---------------------|---------|
| `analyst-01` | `analyst-dev-pass`  | analyst |
| `admin-01`   | `admin-dev-pass`    | admin   |
| `viewer-01`  | `viewer-dev-pass`   | viewer  |

### Incident graph view (agreement section 2: "evidence/graph")

    GET /api/v1/incidents/{incident_id}/graph
        -> {"incident_id": "...", "available": true|false, "nodes": [...], "edges": [...], "truncated": false}

Best-effort, not a hard dependency: the graph backend is Student 3's Neo4j knowledge graph
(`knowledge_graph/incident_view.py`, `get_incident_graph`). `available: false` is a normal, successful
response -- it means there is no graph view right now (the heavy graph/vector dependencies are not
installed, Neo4j is unreachable, or the graph is not initialized), not an error. `available: true`
with empty `nodes`/`edges` means the graph backend answered but has no data for this particular
incident -- expected for most incidents today, since (per `docs/Aya_student3_handoff.md`) the graph
currently only has data for the synthetic demo/test namespaces, not real backend-generated incidents.
Evidence (`GET .../evidence`, above) is unaffected either way.

This route lazily imports `knowledge_graph.incident_view` inside the handler (not at module load
time), so the rest of the API keeps working with only `backend/requirements.txt` installed; only this
one route needs `requirements-rag.txt` (neo4j + qdrant-client) to produce real graph data. The
underlying Neo4j call is synchronous, so it runs in a threadpool rather than blocking the event loop.

### Experiment summary (agreement section 5: "experiment summary")

    GET /api/v1/evaluation/results
        -> {"results": [{"name": "...", "kind": "json"|"csv"|"md"|"other", "size_bytes": N, "modified_at": "..."}], ...}
    GET /api/v1/evaluation/results/{name}
        -> {"name": "...", "kind": "json"|"csv"|"md"|"other", "text": "..."}

There is no live MLflow server wired up for this deployment, so instead of a metrics dashboard
backed by a tracking server, this surfaces the result/report files the evaluation scripts already
write to `evaluation/results/*.json|csv|md` -- listing them (most recent first) and serving one
file's raw content for preview. These files' schemas vary a lot script to script (compare
`student2_agent_comparison_*.json` to `tool_latency_graph_smoke.json`), so this deliberately does
**not** attempt to normalize or interpret them into a single "metrics" shape -- it surfaces them
as-is, same as a human opening the file themselves.

The content route only serves a bare filename inside `evaluation/results/` (rejects anything with a
path separator or `.`/`..`, so it cannot be used to read arbitrary files on the server) and caps
what it will read at 5 MB (`422 VALIDATION_ERROR` above that, so a large file doesn't get crammed
into one JSON response).

### Controlled alert simulator (agreement section 1: "Wazuh *or* controlled alert simulator")

No student role in the team agreement actually owns deploying real Wazuh (`infra/wazuh/` has the
stock single-node Wazuh Docker stack, but nothing wires its alerts into this API). The agreement's
own architecture line treats a controlled simulator as an equally valid detection source, and
`AlertSource.simulator` (`contracts/models.py`) is already a first-class contract value for exactly
this -- so `scripts/alert_simulator.py` posts synthetic, contract-valid `AlertEvent` payloads
straight to `POST /api/v1/alerts`, the same intake route a real Wazuh webhook would use. Everything
downstream (incident creation, investigation, evidence, response proposals) only ever sees a
validated `AlertEvent` and cannot tell the difference.

    python scripts/alert_simulator.py --list
    python scripts/alert_simulator.py --scenario ssh_brute_force
    python scripts/alert_simulator.py --all
    python scripts/alert_simulator.py --scenario port_scan --count 3 --interval 2

Five scenarios ship today (`ssh_brute_force`, `port_scan`, `suspicious_login_geo`,
`malware_signature_hit`, `privilege_escalation`); adding another is one entry in the `SCENARIOS`
dict at the top of the script, nothing else changes. If the team later wires up the real Wazuh
stack in `infra/wazuh/` to forward alerts too, that's separate follow-up work and doesn't replace
this -- `source: "simulator"` stays valid either way.

## Settings (environment variables or `backend/.env`, see `.env.example`)

`DATABASE_URL`, `SEED_DEMO`, `RUNNER`, `MOCK_RUNNER_DELAY` (default 0.6), `JOB_TIMEOUT_SECONDS` (default 120),
`WS_POLL_SECONDS` (default 0.5), `ALLOWED_ORIGINS`, `JWT_SECRET` (**set this outside local dev**),
`JWT_ACCESS_TOKEN_HOURS` (default 8).

### Database messages

The server stops at start-up, with a message that never contains the password, when: the address is not valid or the
driver is missing (`pip install -r backend/requirements.txt`); the host cannot be found or reached; the password or
the user is wrong (check the port: another server may own it); the database does not exist; the database is empty,
older than the code (`alembic -c backend/alembic.ini upgrade head`), or newer than the code (`git pull`; never downgrade data).

## Tests

    python -m pytest -q                      # SQLite
    # PostgreSQL too (the database name MUST end with _test: it is wiped before every test):
    docker exec soc-pg psql -U soc -d soc -c "CREATE DATABASE soc_test"
    $env:TEST_DATABASE_URL = "postgresql+psycopg://soc:dev_password@localhost:5432/soc_test"   # PowerShell (use 5433 if that is your port)
    python -m pytest -q

## What the database itself enforces (migration 0001)

- `audit_events` and `action_decisions`: append-only (UPDATE, DELETE and, on PostgreSQL, TRUNCATE are refused).
- `action_proposals`: never deleted, and action, incident, type, parameters, expiry and hash cannot change.
- One decision per action (unique), and a decision must carry the stored proposal's hash (composite foreign key).
- A decision is taken with the proposal row locked, so two people cannot decide the same action at once.
- `incident_events` (migration 0002) is append-only too, and live events are checked against a typed payload per type.
- `evidence` (migration 0003): an evidence id is unique inside one incident (not globally).
- `users` (migration 0005): username is unique; nothing else about auth is enforced at the database level.

## Changing the schema

Edit `db/models.py`, then:

    alembic -c backend/alembic.ini revision --autogenerate -m "what changed" --rev-id 0006   # next free number

Read the generated file in `migrations/versions/` before committing it. `tests/test_db.py` fails if the models and
the migrations disagree. After a contract change also run `python -m backend.export_openapi`.

## Backup and restore (PostgreSQL in Docker)

    docker exec soc-pg pg_dump -U soc soc > soc-backup.sql
    Get-Content soc-backup.sql | docker exec -i soc-pg psql -U soc -d soc_restored

## Optional read-only SOC assistant (Student 4)

`POST /api/v1/chat` accepts `{ "question": "What does the evidence mean?", "incident_id": "inc-001" }` (omit/null incident_id for general SOC questions). Requires an authenticated analyst or admin; the existing application-wide incident read permission model applies. The server loads current incident fields, its current investigation, up to three cited MITRE/CVE excerpts and up to three current action statuses. It does not forward raw alerts/logs, action parameters, auth tokens, or client-supplied context. Common credential assignments are redacted as a best-effort safeguard, not a guarantee that sensitive data is absent. Use synthetic/development data only.

The independent chat module uses the existing fixed local Qwen endpoint (`http://127.0.0.1:8080/v1/chat/completions`, alias `qwen-soc-v1`). No new dependency, environment variable or database migration is needed. The model sees one bounded question at a time (600 characters, first 800 UTF-8 bytes after redaction; some excerpt/context fields are clipped); no new retrieval, chat persistence, tools, execution or approval. Requests are serialized per backend process for chat (investigations are independent), use a connection/read timeout, and fail cleanly if the local model is unavailable. Start the existing model-server before use. Model answers are unverified and may hallucinate; never rely on them for approval or real remediation. Keep the local model on loopback, and validate the security policy before production deployment.

Run targeted checks: `python -m pytest -q tests/test_chat_assistant.py tests/test_api_v1.py tests/test_auth.py`. Model transport is mocked; a separate live demonstration is needed with Qwen.

## Security overview statistics

`GET /api/v1/statistics/overview?period=30d` is a read-only authenticated endpoint.
Periods `7d`, `30d` and `12mo` cover UTC calendar days/months including the current
partial day/month, through the server's current time. Counts cover all incidents
created in the period, regardless of pagination, and their current workflow state.
Classifications use only the current investigation, with provisional findings identified.
Actions and decisions belong to those incidents. The duration averages use only
valid recorded timestamps and expose sample counts. Resolution means workflow
completion, not proof of real remediation. No new database migration is required.

## Incident notification inbox

Migration `0006` adds a personal read-receipt table; existing incidents, users,
approvals and audit records are unchanged. Run `alembic -c backend/alembic.ini upgrade head`.
Authenticated users can list the latest 30 incident creations at
`GET /api/v1/notifications`, including read items. `unread_count` only counts that
bounded inbox, not all historical incidents. `POST /api/v1/notifications/read`
accepts 1–30 incident IDs, marks those existing incidents read for the current
authenticated account only, and returns the updated inbox. This is idempotent;
it does not change incident status or approve any action. New arrivals are
unread by default, even if an earlier inbox snapshot was marked read.

## Incident PDF report

Analysts/admins can download `GET /api/v1/incidents/{incident_id}/report` after the current investigation completes (including provisional needs_review). The PDF is a read-only database snapshot: stored findings, alert records, cited evidence and provenance, current proposed actions, decisions, sandbox outcomes and latest 100 incident events. No new model inference or execution. A reviewed provisional result still has unknown confidence. Resolved means workflow completion, not proven remediation. Exports are limited to 40 alerts, evidence references and action references per section; long text is explicitly truncated. Non-Western characters are shown as visible escapes in the built-in PDF font. Install backend/requirements.txt for ReportLab and PDF tests. No new migration.
