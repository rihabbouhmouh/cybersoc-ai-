"""Alembic environment. The database URL comes from DATABASE_URL (or backend/.env)."""
import os
from pathlib import Path

from alembic import context
from sqlalchemy import create_engine, pool

from backend.db import models  # noqa: F401  (registers the tables)
from backend.db.base import Base
from backend.db.engine import normalize_url

config = context.config
target_metadata = Base.metadata


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:  # fall back to backend/.env so the CLI sees the same setting as the server
        from backend.settings import get_settings

        url = get_settings().database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not set (see backend/.env.example)")
    return normalize_url(url)


def run_migrations_offline() -> None:
    context.configure(url=_database_url(), target_metadata=target_metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")  # given by backend.db.migrate and by tests
    if connection is not None:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = create_engine(_database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
