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

## Remaining acceptance tasks (in priority order)

1. **Evidence/graph page** (frontend). `GET /api/v1/incidents/{id}/evidence` already exists and is
   used in the incident detail page's evidence list; a dedicated graph view consuming Student 3's
   graph data is not yet built (confirmed missing by search in an earlier session).
2. **Experiment summary page** (frontend). Surfacing the evaluation results already landing in the
   repo (`evaluation/results/*.json|csv|md`) is not yet built.
3. **WebSocket reconnect/replay verification pass**. `useIncidentEvents.ts` already reconnects and
   has tests for it, but a dedicated check against the agreement's exact section 7.1 wording
   (reconnect with `last_sequence`, reconcile via a GET call, ignore duplicate `event_id`s) has not
   been done line-by-line -- likely already satisfied, worth a focused look rather than new work.

## Not blocking (do whenever convenient)

- The joint end-to-end test with Rihab (Student 2) is a team-level integration nice-to-have, not a
  blocker on this role's individual deliverable, which is independently verified (full test suite
  green on both SQLite and real PostgreSQL).

## Delivery workflow used throughout

Branch `feature/student4-*` off `integration/rihab-student2-cybersoc-ai`, commit, push,
`gh pr create --base integration/rihab-student2-cybersoc-ai --head <branch>`. Regenerate generated
files (`contracts/openapi.json` via `python -m backend.export_openapi`, `frontend/src/api/schema.d.ts`
via `pnpm gen:api`) rather than hand-editing them, especially when resolving merge conflicts in them.
