#!/bin/sh
# Starts the API. Settings come from environment variables (see backend/.env.example);
# nothing secret is stored in the image.
set -eu

# With a real database the schema must be migrated first (the server refuses to start otherwise).
# Set RUN_MIGRATIONS=0 if migrations are run by a separate job.
if [ -n "${DATABASE_URL:-}" ] && [ "${RUN_MIGRATIONS:-1}" = "1" ]; then
    echo "Applying database migrations..."
    alembic -c backend/alembic.ini upgrade head
fi

# ONE worker on purpose: investigations run as background jobs inside this process.
exec uvicorn backend.main:app --host 0.0.0.0 --port 8000 --workers 1
