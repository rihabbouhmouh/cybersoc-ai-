# Running the backend and frontend in Docker (Student 4)

Two images: `cybersoc-backend` (FastAPI) and `cybersoc-frontend` (React built once, served by nginx).
Student 1 wires them into `infra/compose.yaml`; this page is what they need to know.

## Build

Backend (from the repository root, it needs the shared `contracts/` folder):

    docker build -f backend/Dockerfile -t cybersoc-backend .

Frontend (from `frontend/`; use the Node major version written in `frontend/.node-version`):

    cd frontend
    docker build --build-arg NODE_VERSION=22 -t cybersoc-frontend .

## Settings (environment variables, nothing secret is stored in an image)

| Variable | Service | Meaning |
|---|---|---|
| `DATABASE_URL` | backend | `postgresql+psycopg://user:password@host:5432/db`. Unset = throw-away in-memory demo database. |
| `RUN_MIGRATIONS` | backend | `1` (default): run `alembic upgrade head` at start when `DATABASE_URL` is set. `0` if a separate job migrates. |
| `RUNNER` | backend | `package.module:Name`. Unset = mock runner. |
| `ALLOWED_ORIGINS` | backend | Extra browser origins for the WebSocket (needed only behind another proxy or another domain). |
| `JOB_TIMEOUT_SECONDS`, `MOCK_RUNNER_DELAY`, `SEED_DEMO`, `WS_POLL_SECONDS` | backend | See `backend/.env.example`. |
| `BACKEND_URL` | frontend | Where nginx forwards `/api` (default `http://backend:8000`). |

## Try it on one machine (PowerShell, Postgres container `soc-pg` already running)

    docker network create soc-net
    docker network connect soc-net soc-pg
    docker run -d --name soc-backend --network soc-net -p 8000:8000 `
      -e DATABASE_URL=postgresql+psycopg://soc:dev_password@soc-pg:5432/soc cybersoc-backend
    docker run -d --name soc-frontend --network soc-net -p 8080:8080 `
      -e BACKEND_URL=http://soc-backend:8000 cybersoc-frontend

Inside the Docker network the database port is 5432 (5433 is only the port published on your PC).
Then open http://localhost:8080 and check `docker ps` shows both as `healthy`.
Clean up: `docker rm -f soc-frontend soc-backend`.

## Example for Student 1 (adapt to infra/compose.yaml)

    services:
      backend:
        build: { context: .., dockerfile: backend/Dockerfile }
        environment:
          DATABASE_URL: postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@postgres:5432/${POSTGRES_DB}
        depends_on: { postgres: { condition: service_healthy } }
      frontend:
        build: { context: ../frontend, args: { NODE_VERSION: "22" } }
        ports: ["8080:8080"]
        environment: { BACKEND_URL: "http://backend:8000" }
        depends_on: { backend: { condition: service_healthy } }

## Rules to keep

- Run ONE backend instance: investigations are background jobs inside the process.
- nginx keeps the `Host` header with its port. The WebSocket origin check compares it with the page origin;
  if another proxy sits in front, forward `Host` the same way or list the public origin in `ALLOWED_ORIGINS`.
- TLS (https/wss) is not handled here: terminate it in the reverse proxy (agreement: TLS outside localhost).
- nginx starts only when `BACKEND_URL`'s host resolves. In Compose use `depends_on: service_healthy`.
- Not done yet: a Content-Security-Policy header, image vulnerability scan in CI.
