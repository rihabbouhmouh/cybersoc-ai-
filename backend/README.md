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

2. Create the tables, once, and again after every new migration:

        alembic -c backend/alembic.ini upgrade head

3. Optional demo data (safe to run twice):

        python -m backend.db.seed

4. Start the server: `uvicorn backend.main:app --reload`.
   If the database is not migrated the server stops at once and prints the command above.

Data now survives restarts. A seeded action expires after 24 hours and the database keeps it frozen:
start an investigation on any incident to get a fresh action.

## Tests

    python -m pytest -q                      # SQLite
    # PostgreSQL too (the database name MUST end with _test: it is wiped before every test):
    docker exec soc-pg psql -U soc -d soc -c "CREATE DATABASE soc_test"
    $env:TEST_DATABASE_URL = "postgresql+psycopg://soc:dev_password@localhost:5432/soc_test"   # PowerShell
    python -m pytest -q

## What the database itself enforces (migration 0001)

- `audit_events` and `action_decisions`: append-only (UPDATE, DELETE and, on PostgreSQL, TRUNCATE are refused).
- `action_proposals`: never deleted, and action, incident, type, parameters, expiry and hash cannot change.
- One decision per action (unique), and a decision must carry the stored proposal's hash (composite foreign key).
- A decision is taken with the proposal row locked, so two people cannot decide the same action at once.

## Changing the schema

Edit `db/models.py`, then:

    alembic -c backend/alembic.ini revision --autogenerate -m "what changed" --rev-id 0002

Read the generated file in `migrations/versions/` before committing it. `tests/test_db.py` fails if the models and
the migrations disagree. After a contract change also run `python -m backend.export_openapi`.

## Backup and restore (PostgreSQL in Docker)

    docker exec soc-pg pg_dump -U soc soc > soc-backup.sql
    Get-Content soc-backup.sql | docker exec -i soc-pg psql -U soc -d soc_restored
