"""RUNNER setting: the runner is chosen by import path when the app is built.

Runs on SQLite, and on PostgreSQL too when TEST_DATABASE_URL is set.
"""
import json
from pathlib import Path

import pytest

# Must come first: it skips this whole module when SQLAlchemy or Alembic are not installed.
from _backend_support import NOW, app, client, clock, db_kind, empty_engine, store, settings_for_tests  # noqa: F401
from fastapi.testclient import TestClient  # noqa: E402

from backend.app import create_app  # noqa: E402
from backend.auth import User, get_current_user  # noqa: E402
from backend.runner import MockRunner  # noqa: E402
from backend.runner_loader import RunnerConfigError  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"


def new_incident(store, n: int) -> str:
    from contracts.models import AlertEvent
    data = json.loads((EXAMPLES / "alert_event.json").read_text(encoding="utf-8"))
    data["event_id"], data["alert"]["external_id"] = f"evt-fix-{n}", f"ext-fix-{n}"
    return store.add_alert(AlertEvent.model_validate_json(json.dumps(data)))[1]


def test_runner_setting_picks_the_runner_by_import_path(store):
    application = create_app(store, inline_jobs=True, settings=settings_for_tests(runner="_fake_runners:GoodRunner"))
    application.dependency_overrides[get_current_user] = lambda: User(id="analyst-01", role="analyst")
    from _fake_runners import GoodRunner
    assert isinstance(application.state.jobs.runner, GoodRunner)
    incident_id = new_incident(store, 12)
    with TestClient(application) as c:
        r = c.post(f"/api/v1/incidents/{incident_id}/investigations", headers={"Idempotency-Key": "key-fix-0002"}, json={})
        assert r.status_code == 202 and r.json()["status"] == "completed"


def test_default_runner_is_the_mock_and_an_explicit_runner_argument_wins(store, monkeypatch):
    # Test the actual default independently of the developer's local runner.
    monkeypatch.delenv("RUNNER", raising=False)
    defaults = settings_for_tests(_env_file=None)
    assert isinstance(create_app(store, inline_jobs=True, settings=defaults).state.jobs.runner, MockRunner)
    own = MockRunner()
    assert create_app(store, runner=own, settings=settings_for_tests(runner="_fake_runners:GoodRunner")).state.jobs.runner is own


def test_a_bad_runner_setting_stops_start_up_with_a_clear_message(store):
    with pytest.raises(RunnerConfigError, match="cannot import"):
        create_app(store, settings=settings_for_tests(runner="agents.missing:Runner"))
