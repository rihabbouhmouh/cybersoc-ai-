# Student 4 (Hafsa) progress and remaining acceptance work

Role (team agreement, section 2): product UI, backend public APIs, action authorization.
Authoritative source of truth: `CyberSOC_Team_Architecture_and_Integration_Agreement` (10 Oct 2026).

## Implemented and merged

- FastAPI `/api/v1` backend: contract-first Pydantic models, versioned routes, standard error
  envelope (`ErrorResponse`/`ErrorCode`), correlation-id propagation, OpenAPI export.
- SQLAlchemy 2.x + Alembic, SQLite (dev/test) and PostgreSQL, with database-level safety triggers
  (append-only audit/decisions, immutable proposal fields, one decision per action).
- Incidents, alerts, investigations (background jobs with live events), evidence, action proposals,
  decisions and the Security Gate (role, identity, expiry, hash, `needs_review` checks).
- `needs_review` investigation status: the gate blocks *approval* (never rejection) of an action
  whose investigation has not yet been cleared by `POST /investigations/{job_id}/review`.
- Sandbox action executor (Step 7): simulated execution only, never a real device, with its own
  recovery-on-restart handling and audit trail.
- WebSocket live events (`/api/v1/ws/incidents`) with one-use tickets, origin checking, and
  reconnect-and-catch-up via `GET .../events?after_sequence=`.
- React + TypeScript frontend: incident list/detail, investigation timeline, live activity feed,
  evidence list, the approval screen (second confirmation, exact proposal hash sent, idempotent
  retries, safe-link filtering, no raw HTML).
- **Step 8 -- real authentication (this round).** See below.

## Step 8: authentication (just completed)

Replaced the `DEV_USER` stub (`backend/auth.py`) with real JWT-based login, closing the item the
agreement explicitly requires (section 5: "Auth: bearer JWT or session-based identity; analyst/admin
roles for decisions") and that the codebase's own docstring had already flagged as the next step.

**Design decisions (confirmed with Hafsa before building):**
- Token storage: `sessionStorage` on the frontend (cleared when the tab closes; never a storage that
  would persist it across browser restarts).
- Role is **never** trusted from the JWT. `get_current_user()` re-reads the user's current role and
  `is_active` flag from the `users` table on *every* request, so a promotion, demotion or
  deactivation takes effect on the very next call, not on the next login.
- Token lifetime: 8 hours.
- Three dev/demo accounts seeded by migration, matching the ids already used throughout the demo
  data and existing tests: `analyst-01` (analyst), `admin-01` (admin), `viewer-01` (viewer).
  Passwords: `analyst-dev-pass`, `admin-dev-pass`, `viewer-dev-pass` -- dev/local only, rotate or
  disable before any real deployment.
- Scope: authentication now required on **every** route except `POST /alerts` (a different actor --
  the Wazuh webhook / alert simulator -- with its own, separately-scoped authentication left for
  later) and `GET /health` (liveness probe, stays open by design).

**Backend changes:**
- `backend/auth.py` rewritten: bcrypt password hashing/verification, JWT encode/decode (`PyJWT`,
  HS256), `get_current_user()` now a real FastAPI dependency reading `Authorization: Bearer <token>`.
- `backend/db/models.py`: new `UserRow` (`users` table).
- `backend/migrations/versions/0005_users.py`: creates `users`, seeds the three dev accounts.
- `backend/store.py`: `get_user()` / `get_user_by_username()`.
- `backend/api/models.py`: `LoginRequest`, `LoginResponse`, `CurrentUser`.
- `backend/api/v1.py`: new `POST /api/v1/auth/login`, `GET /api/v1/auth/me`; `Depends(get_current_user)`
  added to every previously-open read route (`list_incidents`, `get_incident`, `get_investigation`,
  `get_evidence`, `get_action`, `list_events`, `list_incident_actions`).
- `backend/settings.py` / `backend/.env.example`: `JWT_SECRET` (**must be overridden outside local
  dev**), `JWT_ACCESS_TOKEN_HOURS` (default 8).
- `requirements.txt` / `backend/requirements.txt`: added `PyJWT`, `bcrypt`.
- **No changes needed** to `backend/gate.py` or the WebSocket ticket methods in `backend/store.py`:
  both already worked purely off whatever `get_current_user()` returned (`user.id`/`user.role`), so
  making that identity real was enough to make approval-identity and WS-ticket issuing genuinely
  secure, with zero code changes there.
- `tests/test_auth.py` (new): login success/failure/inactive-account, expired/invalid/wrong-secret
  tokens, protected-route 401 without a token, `/health` and `/alerts` staying open, role and
  deactivation taking effect on the very next request without a new login, `require_roles`/gate
  behavior unaffected.
- `tests/_backend_support.py`: the `app` fixture now defaults `get_current_user` to the old
  `analyst-01`/analyst identity, so every pre-existing test keeps working unchanged; a test that
  cares about auth itself pops or replaces that override.
- A handful of pre-existing tests that build their own `TestClient(create_app(...))` directly
  (bypassing the `app`/`client` fixtures) needed the same override added by hand:
  `test_api_v1.py::test_default_app_uses_an_in_memory_database_with_demo_data`,
  `test_runner_setting.py::test_runner_setting_picks_the_runner_by_import_path`, and three tests in
  `test_live.py`. `test_api_v1.py`'s route-count test and `test_database_messages.py`'s migration-head
  message test were updated for the two new routes / new migration head. `contracts/openapi.json`
  regenerated.
- **217 backend tests pass** (SQLite; PostgreSQL variants skip here for lack of `TEST_DATABASE_URL`,
  but ran clean on real PostgreSQL in earlier steps and nothing about this change is SQLite-specific).

**Frontend changes:**
- `src/auth/session.ts`: sessionStorage-backed session (token, user id, role), with a
  content-addressed cache so it is safe to use as a `useSyncExternalStore` snapshot.
- `src/auth/AuthContext.tsx` / `useAuth()`: `login()`, `logout()`, reactive `session`.
- `src/auth/RequireAuth.tsx`: route guard, redirects to `/login` and remembers where the user was
  headed.
- `src/pages/LoginPage.tsx`: the sign-in form; already-signed-in visits redirect away.
- `src/api/client.ts`: a middleware attaches `Authorization: Bearer <token>` to every call, and
  clears the session on any 401 (except from `/auth/login` itself, where a wrong password must not
  wipe an unrelated existing session).
- `src/App.tsx`: dev banner and `DEV_USER_ID` stub removed; header now shows the signed-in user and
  a sign-out button; `/` and `/incidents/:id` wrapped in `RequireAuth`.
- **Important fix while wiring this up:** `src/components/ActionCard.tsx` was still sending the
  hard-coded `DEV_USER_ID` ("analyst-01") as `approved_by` on every decision. Since the Security
  Gate requires `approved_by == the authenticated caller`, this would have made every approval from
  any account other than `analyst-01` fail with 403 the moment real auth landed. Fixed to use the
  actual signed-in user's id.
- `src/security.test.ts`: updated for the chosen storage strategy -- `localStorage` stays forbidden
  everywhere, `sessionStorage` is now allowed but confined to `src/auth/session.ts` alone (a new
  dedicated check fails the build if it appears anywhere else); the stale `VITE_DEV_USER_ID` allow-
  list entry removed.
- `frontend/.env.example`: the now-meaningless `VITE_DEV_USER_ID` removed (no public settings exist
  today; the signed-in identity comes from `/login`, not a build-time value).
- New tests: `src/auth/session.test.ts`, `src/auth/AuthContext.test.tsx`, `src/auth/RequireAuth.test.tsx`,
  `src/pages/LoginPage.test.tsx`, `src/api/client.test.ts`. Existing component tests
  (`ActionCard.test.tsx`, `InvestigationCard.test.tsx`, `IncidentDetailPage.test.tsx`,
  `IncidentListPage.test.tsx`) needed `src/test/render.tsx` updated to wrap with `AuthProvider` and
  seed a default signed-in test session -- no changes to the tests' own assertions.
- `pnpm gen:api` re-run (new `/auth/login`, `/auth/me` schemas).
- **100 frontend tests pass, `tsc -b` and `vite build` both clean.**

**Dev accounts (local/demo only):**

| username     | password            | role    |
|--------------|---------------------|---------|
| `analyst-01` | `analyst-dev-pass`  | analyst |
| `admin-01`   | `admin-dev-pass`    | admin   |
| `viewer-01`  | `viewer-dev-pass`   | viewer  |

## Grafana embed/link with RBAC gating (agreement section 2) -- done

Student 1 already built and runs Grafana (`infra/observability/compose.observability.yaml`), with
two provisioned dashboards with stable `uid`s (`cybersoc-model-inference`, `cybersoc-service-logs`).
Two approaches were possible: a true iframe embed (needs Student 1 to turn on
`GF_SECURITY_ALLOW_EMBEDDING` and likely anonymous auth -- a cross-team infra change) or a role-gated
link that opens Grafana in a new tab (self-contained, no infra change). Chose the link: simpler,
no cross-team dependency, and Grafana's own admin login remains the real credential boundary for
that system either way -- this is purely a navigational convenience, same as the rest of the app's
role gating (backend re-checks roles live; nothing here is a trust boundary).

- `src/pages/ObservabilityPage.tsx` (new): lists both dashboards with deep links
  (`${VITE_GRAFANA_URL}/d/<uid>`, opened `target="_blank" rel="noreferrer noopener"`), visible only
  to `analyst`/`admin` roles; a `viewer` sees an explanatory message instead (role check is UI-only,
  like the rest of the frontend -- see note above).
- `src/App.tsx`: added the `/observability` route (wrapped in `RequireAuth`, same as the other
  authenticated routes) and a header nav link, shown only when signed in.
- `VITE_GRAFANA_URL` (new, public, non-secret): added to `frontend/.env.example` (defaults to
  `http://localhost:3000`, matching the compose file) and allow-listed in `src/security.test.ts`'s
  environment-variable check. No new `vite-env.d.ts` needed -- `vite/client`'s built-in
  `ImportMetaEnv` already has a permissive index signature.
- `src/styles.css`: added `.dashboard-list`/`.dashboard-item`/`a.primary` rules.
- New test: `src/pages/ObservabilityPage.test.tsx` (role gating for viewer vs analyst/admin, correct
  `href`/`target`/`rel` on both links).
- `frontend/README.md` Pages section updated.
- **103 frontend tests pass, `tsc -b` and `vite build` both clean.**

## Evidence/graph page (agreement section 2) -- done

`GET /api/v1/incidents/{id}/evidence` already existed and was already shown in the incident detail
page's evidence list before this step. What was missing was the "graph" half: Student 3 had already
built and handed off everything needed (`knowledge_graph/incident_view.py`'s `get_incident_graph`,
and `knowledge_graph/view_contracts.py`'s `IncidentGraphResult`/`GraphNode`/`GraphEdge`, explicitly
left with "no HTTP route here... own the HTTP route" for Student 4 -- see
`docs/Aya_student3_handoff.md`'s owner-handoff table). This step owns that route and the frontend
view on top of it.

- `backend/api/models.py`: new `IncidentGraph(Envelope)` response model (`incident_id`, `available`,
  `nodes`, `edges`, `truncated`), importing `GraphNode`/`GraphEdge` from
  `knowledge_graph/view_contracts.py` (Student 3 owns these, imported never copied -- same
  convention as `Evidence`). These are plain pydantic with no heavy dependencies, so importing them
  at module load time is safe.
- `backend/api/v1.py`: new `GET /incidents/{incident_id}/graph` route. **Lazily** imports
  `knowledge_graph.incident_view` (and `neo4j.exceptions.GqlError`) inside the handler, not at
  module load time -- that module transitively pulls in the neo4j driver and (via `rag.vector`)
  `qdrant_client`, real but heavy dependencies that most of the backend, and most local dev work,
  does not need. If the import fails, or `get_incident_graph` raises `ValueError`/`RuntimeError`
  (not configured / not initialized -- see `knowledge_graph/incident_view.py`) or a `GqlError`
  (Neo4j itself unreachable), the route returns `200 {"available": false, "nodes": [], "edges": [],
  "truncated": false}` rather than a 500 -- this is an expected, common state (the graph backend
  today only has data for Student 3's synthetic demo/test namespaces, not real backend-generated
  incidents), not a bug. The underlying call is synchronous (a blocking Neo4j query), so it runs in
  a threadpool, per Student 3's handoff note ("using a threadpool in async handlers").
- `contracts/openapi.json` regenerated (16 routes now).
- New tests in `tests/test_api_v1.py`: unknown incident 404, graceful degradation when the module
  isn't importable (simulated via `sys.modules`), when `get_incident_graph` raises
  `ValueError`/`RuntimeError`, when Neo4j itself is unreachable (`ServiceUnavailable`), and the
  success path with real `GraphNode`/`GraphEdge` data. Auth itself is covered generically by
  `test_auth.py` (same `Depends(get_current_user)` as every other route).
- Frontend: `useIncidentGraph` hook (`frontend/src/api/hooks.ts`); new `GraphView` component
  (`frontend/src/components/GraphView.tsx`) -- a grouped list by node type plus a plain-text
  relationships list, not a canvas/force-graph library, since incidents here have at most a handful
  of nodes; wired into `IncidentDetailPage.tsx` under a new "Graph" heading, right after Evidence.
  `available: false` renders a plain explanatory message, never an error state.
- New tests: `frontend/src/components/GraphView.test.tsx`, plus two new cases in
  `IncidentDetailPage.test.tsx` (no graph data vs. graph data present).
- `backend/README.md` and `frontend/README.md` updated.
- **817 backend tests pass (sandbox, SQLite only), 110 frontend tests pass, `tsc -b` and `vite
  build` both clean.** (Installed `qdrant-client` in the sandbox to actually exercise the
  success/degraded code paths under test, matching what `backend-checks.yml` CI already installs
  via `requirements-rag.txt`.)

## Experiment summary page (agreement section 5) -- done

There is no live MLflow server wired up in this deployment, so rather than a metrics dashboard
backed by a tracking server, this surfaces the evaluation scripts' own result/report files
(`evaluation/results/*.json|csv|md`, ~37 files today) as-is: a list (name, kind, size, modified time,
most recent first) plus a raw-content preview of one selected file. These files' schemas are too
heterogeneous file-to-file (compare `student2_agent_comparison_*.json` to
`tool_latency_graph_smoke.json`) to normalize into one "metrics" shape, so this deliberately does not
attempt semantic interpretation -- same read a human would get opening the file.

- Backend: `GET /api/v1/evaluation/results` (list) and `GET /api/v1/evaluation/results/{name}`
  (raw content), both JWT-protected. The content route rejects any name containing a path separator
  or `.`/`..` (path-traversal defense, tested with `..`, `%2e%2e`, `..%2fresult.json`) and caps reads
  at 5 MB (`422 VALIDATION_ERROR` above that). `backend/api/models.py` (`EvaluationResultFile`,
  `EvaluationResultsList`, `EvaluationResultContent`), `backend/api/v1.py` (the two routes),
  `tests/test_api_v1.py` (list/content/404/path-traversal/too-large tests).
- Frontend: new `/experiments` page (`ExperimentsPage.tsx`, nav-linked, requires signing in),
  `EvaluationResultContent.tsx` renders by kind -- a table for well-formed CSV, pretty-printed JSON,
  plain preformatted text otherwise (including `.md`: no markdown-rendering library in this app, by
  choice, so reports are shown as text, never as rendered HTML -- keeps the no-`dangerouslySetInnerHTML`
  security posture and adds zero new dependencies). `frontend/src/api/hooks.ts`
  (`useEvaluationResults`, `useEvaluationResultContent`), `frontend/src/lib/format.ts`
  (`formatBytes`), `App.tsx` (route + nav link).
- `contracts/openapi.json` regenerated (18 routes total); `frontend/src/api/schema.d.ts` regenerated.
- **825 backend tests pass (sandbox, full suite including neo4j/qdrant-backed tests), 186 skipped,
  122 frontend tests pass, `tsc -b` and `vite build` both clean.**

## WebSocket reconnect/replay verification pass (agreement section 7.1) -- done

Checked `useIncidentEvents.ts` line-by-line against the agreement's exact wording: *"Client
reconnects with `last_sequence`, calls GET incident/investigation to reconcile, and ignores
duplicate `event_id`. Server may retain only a short replay window."*

- Reconnects with `last_sequence` -- already correct (sent on every `subscribe` message).
- Ignores duplicate `event_id` -- already correct (`seen` set keyed by `event_id`).
- **Reconciles via a GET call -- was NOT actually satisfied.** The existing code only triggered a
  REST refetch (`invalidateQueries`) from inside the live-event branch, never from the `"subscribed"`
  control message itself. Since the agreement explicitly allows the server to retain only a short
  replay window, a reconnect after a longer gap can be re-subscribed and confirmed with **zero**
  events replayed -- in which case nothing was ever going to trigger a refetch, and the page would
  stay stale indefinitely with no way to tell. The existing reconnect test only exercised the happy
  path where the server *does* replay the missed events, so it didn't catch this.
- **Fix**: `useIncidentEvents.ts` now reconciles with a REST refetch on every re-subscribe (not the
  very first subscribe, which is already backed by a fresh fetch on mount), whether or not any
  events get replayed with it. Added
  `test("reconciles via REST on reconnect even when the server replays no events at all")` to
  `useIncidentEvents.test.tsx` covering the zero-events-replayed case directly.
- **123 frontend tests pass** (was 122), `tsc -b` and `vite build` both clean.

## Controlled alert simulator (agreement section 1: "Wazuh *or* controlled alert simulator") -- done

Flagged a gap: no student role in the agreement actually owns deploying real Wazuh (`infra/wazuh/`
has the stock single-node Wazuh Docker stack -- looks like Student 1 dropped it in -- but nothing
forwards its alerts to this API). The agreement's own architecture line already treats a controlled
simulator as an equally valid detection source, and `AlertSource.simulator`
(`contracts/models.py`) is already a first-class contract value for exactly this, so built
`scripts/alert_simulator.py`: posts synthetic, contract-valid `AlertEvent` payloads to the real
`POST /api/v1/alerts` route, same as a real Wazuh webhook would. Five scenarios ship today
(SSH brute force, port scan, suspicious login geo, malware signature hit, privilege escalation);
adding another is one dict entry, nothing else changes. Useful on its own for demos, and directly
unblocks the joint end-to-end test with Rihab below (gives her a real alert to drive investigations
from, instead of needing Wazuh standing up first).

- `tests/test_alert_simulator.py`: every scenario validated against the real `AlertEvent` contract
  model and confirmed accepted (202) by the real `/api/v1/alerts` route; distinct-ids, unknown-
  scenario, and CLI (`--list`, no-args) coverage. **10 passed, 1 skipped** (SQLite/PostgreSQL dual-run
  pattern) on this file alone; full backend suite still green.
- `backend/README.md` documents it; `infra/wazuh/` is left as-is (real-Wazuh forwarding, if the team
  wants it later, is separate follow-up work and doesn't replace this).

## Not blocking (do whenever convenient)

- The joint end-to-end test with Rihab (Student 2) is a team-level integration nice-to-have, not a
  blocker on this role's individual deliverable, which is independently verified (full test suite
  green on both SQLite and real PostgreSQL). The alert simulator above removes one dependency for
  it (a real alert to kick off an investigation with, without needing Wazuh).

## Delivery workflow used throughout

Branch `feature/student4-*` off `integration/rihab-student2-cybersoc-ai`, commit, push,
`gh pr create --base integration/rihab-student2-cybersoc-ai --head <branch>`. Regenerate generated
files (`contracts/openapi.json` via `python -m backend.export_openapi`, `frontend/src/api/schema.d.ts`
via `pnpm gen:api`) rather than hand-editing them, especially when resolving merge conflicts in them.
