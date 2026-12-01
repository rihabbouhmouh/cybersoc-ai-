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

- `/` incident list (filters in the address bar, "Load more" paging)
- `/incidents/:id` incident detail: investigation (follows it live), **live activity** timeline, every recommended
  action with the approval screen, evidence

## Security baseline (checked by tests)

- All text from alerts, logs, evidence and model output is rendered as plain text. No raw HTML.
  `src/security.test.ts` fails the build if `dangerouslySetInnerHTML`, `innerHTML =`, `eval`,
  `new Function`, `document.write`, browser storage or `console.log` appear in the source.
- Links from evidence are shown only if they are plain `https` addresses (`src/lib/safeUrl.ts`).
- Approval screen: shows the exact action and parameters, needs a second confirmation, sends the
  `proposal_hash` that was displayed, blocks the confirmation if the proposal changed meanwhile, and
  reuses the same `decision_id` when retrying after a network error.
- The browser never decides permissions: the backend gate does (role, identity, expiry, hash).
- Only one public setting exists: `VITE_DEV_USER_ID` (see `.env.example`). Never put secrets in `VITE_*`.

## Live updates

The detail page opens a WebSocket (`src/api/useIncidentEvents.ts`): it asks for a one-use ticket, subscribes to the
incident, shows events as plain text, ignores duplicates, and refetches the REST data (which stays the source of
truth). After a disconnection it asks for a new ticket and resumes after the last event it saw. While an
investigation is queued or running it also polls every 2 seconds, so the page still works without the WebSocket.
The dev server forwards the WebSocket too (`ws: true` in `vite.config.ts`): restart `pnpm dev` after pulling this change.

## Known limits (next steps)

- No sign-in yet: the banner says so. Real login, session cookie, CSRF protection, WebSocket ticket and
  security headers come with the authentication step.
- Not built yet: graph view (route not defined), experiment summary, audit page.
