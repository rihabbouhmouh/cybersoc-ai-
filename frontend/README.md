# CyberSOC AI web app (Student 4)

React + TypeScript + Vite. Talks to the FastAPI backend through a dev proxy (`/api` -> `127.0.0.1:8000`).

## Run it

Needs **Node 22.12 or newer (Node 22 LTS recommended)** and pnpm. `pnpm install` stops with a clear message on an older Node.

Why Node 22: Vitest 5 requires Node 22.12+, and Node 20 reached end of life in April 2026.
`jsdom` is pinned to 29.x (jsdom 30+ needs Node 22.22+); you can raise it once everyone is on 22.22 or newer.

Check your version with `node -v`.

    cd frontend
    pnpm install
    pnpm dev            # http://localhost:5173   (start the backend first, see below)

Backend, in another terminal at the repository root, with the Python environment active:

    uvicorn backend.main:app --reload

## Commands

    pnpm test           # unit and component tests (Vitest)
    pnpm typecheck      # TypeScript
    pnpm build          # production build in dist/
    pnpm gen:api        # regenerate src/api/schema.d.ts from ../contracts/openapi.json

After any backend contract change: run `python -m backend.export_openapi` (repository root), then
`pnpm gen:api`. If the API changed, `pnpm typecheck` lists exactly what to fix in the screens.

## Pages

- `/login` sign in with username and password (Step 8). Dev accounts seeded by backend migration 0005:
  `analyst-01` / `analyst-dev-pass`, `admin-01` / `admin-dev-pass`, `viewer-01` / `viewer-dev-pass`.
- `/` incident list (filters in the address bar, "Load more" paging) -- requires signing in first
- `/incidents/:id` incident detail: investigation (follows it live), **live activity** timeline, every recommended
  action with the approval screen, evidence, and a best-effort graph view (nodes/edges grouped by
  type, with a plain "not available right now" message when the graph backend has no data for this
  incident -- that is a normal response, not an error) -- requires signing in first
- `/observability` links out to the Grafana dashboards run by the platform infrastructure (Student 1),
  opened in a new tab -- requires signing in first, and visible only to `analyst`/`admin` roles; a `viewer`
  sees an explanatory message instead of the links. The Grafana base URL is `VITE_GRAFANA_URL` (public,
  non-secret, defaults to `http://localhost:3000`); Grafana enforces its own access control independently.
- `/experiments` experiment summary: lists the files the evaluation scripts write to
  `evaluation/results/` (name, kind, size, last modified, most recent first), and previews one
  selected file's raw content -- a pretty-printed table for well-formed CSV, pretty-printed JSON for
  `.json`, and plain preformatted text otherwise (including `.md`: there is no markdown-rendering
  library in this app, by choice, so reports are shown as text rather than rendered HTML) --
  requires signing in first.

## Security baseline (checked by tests)

- All text from alerts, logs, evidence and model output is rendered as plain text. No raw HTML.
  `src/security.test.ts` fails the build if `dangerouslySetInnerHTML`, `innerHTML =`, `eval`,
  `new Function`, `document.write`, `console.log` or a direct `localStorage` read/write appear in
  the source, and confines `sessionStorage` (the access token) to `src/auth/session.ts` alone.
- Links from evidence are shown only if they are plain `https` addresses (`src/lib/safeUrl.ts`).
- Every route the app calls (other than `/login` itself) requires a signed-in session: an expired,
  invalid or missing token redirects to `/login` (`src/auth/RequireAuth.tsx`); a 401 from any call
  clears the session (`src/api/client.ts`). The token lives in `sessionStorage` only -- cleared when
  the tab closes, never a longer-lived storage (see `src/auth/session.ts` for why).
- Approval screen: shows the exact action and parameters, needs a second confirmation, sends the
  `proposal_hash` that was displayed, blocks the confirmation if the proposal changed meanwhile,
  reuses the same `decision_id` when retrying after a network error, and always submits `approved_by`
  as the actual signed-in user -- never a hard-coded or user-chosen name.
- The browser never decides permissions: the backend gate does (role, identity, expiry, hash), and
  re-reads the role from the database on every request rather than trusting the token's claims.
- No public settings are read from `import.meta.env` beyond Vite's own `MODE`. Never put secrets in `VITE_*`.

## Live updates

The detail page opens a WebSocket (`src/api/useIncidentEvents.ts`): it asks for a one-use ticket, subscribes to the
incident, shows events as plain text, ignores duplicates, and refetches the REST data (which stays the source of
truth). After a disconnection it asks for a new ticket and resumes after the last event it saw. While an
investigation is queued or running it also polls every 2 seconds, so the page still works without the WebSocket.
The dev server forwards the WebSocket too (`ws: true` in `vite.config.ts`): restart `pnpm dev` after pulling this change.

## Known limits (next steps)

- Not built yet: graph view (route not defined), experiment summary, audit page.

## SOC Assistant

Signed-in analysts/admins can open the floating **SOC Assistant** button. On an incident details route the backend automatically loads that incident's current context; elsewhere questions are general. Responses are displayed as plain text. The panel keeps at most eight exchanges in local component memory for display only; each question is independent, and closing the panel, signing out or changing incidents clears it. No new model or chat database is required. The local Qwen server must be running. Do not enter credentials or rely on the response as a security decision.

Run `pnpm test`, `pnpm typecheck` and `pnpm build` after applying the feature. A live demonstration should include one general question, one incident explanation and an unavailable-model error; the existing human review and action approval workflow must remain unchanged.


### SOC workspace redesign

The authenticated workspace uses a responsive dark layout with a sidebar for the existing pages, account controls, and reorganized incident details. The incident list includes a manual refresh, a title/ID search over **loaded** items, and three counts from the loaded, server-filtered result set. They are not database-wide statistics. Use the existing Load more control to include further pages. No new API routes, packages, authentication changes, or new permissions are required. Global statistics, notifications, and PDF exports are separate follow-up work.

The incident detail workspace separates Overview (investigation, proposed actions, live activity), Evidence, and Topology. Section changes retain live state and pending form state; case counts refer only to this incident. The graph remains the backend-provided topology, with a bounded scrollable canvas and an accessible entity/relationship list.

Visual polish adds a collapsible desktop sidebar, structured investigation findings, human-review indicators without changing the backend status, typed activity markers, relevance bars and evidence sorting. Action references are visible by default for pending approval and can be expanded for prior actions.

## Security overview

The sidebar Overview page (`/overview`) displays real server-side incident
statistics, not the loaded incident list's totals. Select 7/30 days or 12 months
(UTC calendar periods), inspect the activity chart, severity and classifications,
review/approval workflow, measured durations and recent incidents. It refetches
every 30 seconds while visible and offers manual refresh. Provisional findings
are identified, missing durations are omitted, and no mock telemetry or invented
threat/confidence score is shown. The existing Incidents route remains unchanged.

## Incident notifications

A bell in the signed-in header polls the latest 30 incident creations every
10 seconds while the page is visible. The badge shows unread items in that
inbox (not a count of the whole database). Open a notification to visit its
incident and mark it read, use the check button for a single item, or mark all
currently displayed unread items read. Read receipts are saved on the backend
per signed-in account and survive reloads and logout/login. Existing incidents
start unread when the feature is first installed. No external notification,
sound or browser permission is needed. An API failure is shown rather than
treated as an empty inbox.

## Incident PDF report

Analysts and admins can select **Download PDF** on an incident after an investigation completes or returns a provisional result. The authenticated request downloads an actual server-generated PDF, without placing bearer tokens in a URL. Reports reflect stored data at export time, including review, decisions and sandbox results; they do not trigger another investigation.
