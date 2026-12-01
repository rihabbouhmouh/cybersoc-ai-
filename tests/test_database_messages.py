"""Database problems are explained in plain words, without echoing the password.

Runs on SQLite, and on PostgreSQL too when TEST_DATABASE_URL is set.
"""
import json
from pathlib import Path

import pytest

# Must come first: it skips this whole module when SQLAlchemy or Alembic are not installed.
from _backend_support import NOW, app, client, clock, db_kind, empty_engine, store, settings_for_tests  # noqa: F401
from backend.db import migrate  # noqa: E402
from backend.db.engine import DatabaseConfigError, make_engine  # noqa: E402
from backend.store import SqlStore  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"


def new_incident(store, n: int) -> str:
    from contracts.models import AlertEvent
    data = json.loads((EXAMPLES / "alert_event.json").read_text(encoding="utf-8"))
    data["event_id"], data["alert"]["external_id"] = f"evt-fix-{n}", f"ext-fix-{n}"
    return store.add_alert(AlertEvent.model_validate_json(json.dumps(data)))[1]


def test_check_schema_says_what_state_the_database_is_in(empty_engine):
    unmigrated = SqlStore(empty_engine)
    with pytest.raises(RuntimeError, match="empty"):
        unmigrated.check_schema()
    migrate.upgrade(empty_engine, "0002")
    with pytest.raises(RuntimeError) as older:
        unmigrated.check_schema()
    assert "0002" in str(older.value) and "0003" in str(older.value) and "alembic" in str(older.value)
    migrate.upgrade(empty_engine)
    with empty_engine.begin() as connection:
        connection.exec_driver_sql("UPDATE alembic_version SET version_num = '0099'")
    with pytest.raises(RuntimeError) as newer:
        unmigrated.check_schema()
    assert "newer than this code" in str(newer.value) and "alembic" not in str(newer.value)


def test_a_malformed_database_url_is_explained_without_echoing_it():
    with pytest.raises(DatabaseConfigError) as caught:
        make_engine("soc:s3cretpw@localhost/soc")  # forgot the scheme
    assert "5433" in str(caught.value) and "s3cretpw" not in str(caught.value)


def test_an_unknown_database_type_is_explained_without_echoing_it():
    with pytest.raises(DatabaseConfigError) as caught:
        make_engine("nosuchdb://soc:s3cretpw@localhost/soc")
    assert "driver" in str(caught.value) and "s3cretpw" not in str(caught.value)
