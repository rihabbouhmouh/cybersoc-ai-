"""Shared fixtures for the backend tests.

Every test that uses the `store` fixture runs twice: on SQLite (always) and on PostgreSQL
(when TEST_DATABASE_URL is set, for example postgresql+psycopg://soc:dev_password@localhost:5432/soc_test).
The PostgreSQL database is WIPED before each test, so its name must end with _test.
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

if os.environ.get("REQUIRE_BACKEND_DEPS"):  # CI: a missing package must fail, not skip
    import alembic  # noqa: F401
    import sqlalchemy  # noqa: F401
else:  # Student 3's workflow installs only requirements-rag.txt: skip our tests there
    pytest.importorskip("sqlalchemy")
    pytest.importorskip("alembic")

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import create_app  # noqa: E402
from backend.auth import User, get_current_user  # noqa: E402
from backend.db import migrate  # noqa: E402
from backend.db.engine import make_engine  # noqa: E402
from backend.db.seed import seed_demo  # noqa: E402
from backend.runner import MockRunner  # noqa: E402
from backend.settings import Settings  # noqa: E402
from backend.store import SqlStore  # noqa: E402

# The pre-Step-8 DEV_USER identity. Every route now requires get_current_user, so the `app`
# fixture overrides it to this by default -- existing tests keep exercising the same identity
# they always did, without needing a real login. A test that cares about auth itself (test_auth.py,
# or a test that wants a different role) pops or replaces this override for the duration of the test:
#   app.dependency_overrides[get_current_user] = lambda: User(id="viewer-01", role="viewer")
#   app.dependency_overrides.pop(get_current_user, None)  # to test the real, unauthenticated path
DEFAULT_TEST_USER = User(id="analyst-01", role="analyst")

NOW = datetime(2026, 11, 12, 10, 0, 0, tzinfo=timezone.utc)
KINDS = ["sqlite", "postgres"]


def database_url(kind: str, tmp_path: Path) -> str:
    """A fresh, empty database (nothing migrated yet) of the requested kind."""
    if kind == "sqlite":
        return f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL is not set (PostgreSQL tests skipped)")
    engine = make_engine(url)
    name = engine.url.database or ""
    if not name.endswith("_test"):
        raise RuntimeError(f"Refusing to wipe database '{name}': a test database name must end with _test")
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP SCHEMA public CASCADE")
        connection.exec_driver_sql("CREATE SCHEMA public")
    engine.dispose()
    return url


@pytest.fixture(params=KINDS)
def db_kind(request):
    return request.param


@pytest.fixture
def clock():
    return {"now": NOW}


@pytest.fixture
def empty_engine(db_kind, tmp_path):
    """A database with no tables."""
    engine = make_engine(database_url(db_kind, tmp_path))
    yield engine
    engine.dispose()


@pytest.fixture
def store(empty_engine, clock):
    """Migrated database with the demo incident (its action expires one hour after NOW)."""
    migrate.upgrade(empty_engine)
    result = SqlStore(empty_engine, clock=lambda: clock["now"])
    seed_demo(result, ttl=timedelta(hours=1))
    return result


def settings_for_tests(**changes) -> Settings:
    """Never reads backend/.env values that matter here; fast polling for WebSocket tests."""
    values = {"database_url": None, "seed_demo": False, "mock_runner_delay": 0.0, "ws_poll_seconds": 0.05}
    return Settings(**(values | changes))


@pytest.fixture
def app(store):
    """Investigations run in the calling thread, so their result is ready when the request returns.
    get_current_user defaults to DEFAULT_TEST_USER (see above) so existing tests need no changes."""
    application = create_app(store, runner=MockRunner(), inline_jobs=True, settings=settings_for_tests())
    application.dependency_overrides[get_current_user] = lambda: DEFAULT_TEST_USER
    return application


@pytest.fixture
def client(app):
    return TestClient(app)
