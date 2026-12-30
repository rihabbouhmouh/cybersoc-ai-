"""Tests for scripts/alert_simulator.py (the "controlled alert simulator" path, agreement section 1:
"Wazuh *or* controlled alert simulator" -- no student role owns deploying real Wazuh, so this is the
agreed lighter-weight detection source). Run from the repository root:  python -m pytest -q
"""
import importlib.util
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

import pytest

from _backend_support import ROOT, app, client, clock, db_kind, empty_engine, store  # noqa: F401
from contracts.models import AlertEvent

SCRIPT_PATH = ROOT / "scripts" / "alert_simulator.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("alert_simulator", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def sim():
    return _load_module()


@pytest.mark.parametrize("scenario", sorted(_load_module().SCENARIOS))
def test_every_scenario_builds_a_contract_valid_alert_event(sim, scenario):
    payload = sim.build_alert(scenario, 1)
    # Raises if the payload doesn't match AlertEvent (contracts/models.py) -- the same model the
    # real /api/v1/alerts route validates against, so this would catch a scenario going stale if
    # the contract changes.
    AlertEvent(**payload)
    assert payload["source"] == "simulator"


def test_every_scenario_is_accepted_by_the_real_alert_intake_route(sim, client):
    for scenario in sorted(sim.SCENARIOS):
        payload = sim.build_alert(scenario, 1)
        response = client.post("/api/v1/alerts", json=payload)
        assert response.status_code == 202, (scenario, response.text)
        body = response.json()
        assert body["incident_id"] and body["alert_id"]


def test_build_alert_gives_distinct_ids_across_calls(sim):
    first = sim.build_alert("ssh_brute_force", 1)
    second = sim.build_alert("ssh_brute_force", 1)  # same n -- ids still must not collide
    assert first["event_id"] != second["event_id"]
    assert first["alert"]["external_id"] != second["alert"]["external_id"]
    assert first["correlation_id"] != second["correlation_id"]


def test_unknown_scenario_is_rejected(sim):
    with pytest.raises(SystemExit):
        sim.build_alert("not-a-real-scenario", 1)


def test_list_prints_every_scenario_and_exits_zero(sim):
    out = io.StringIO()
    with redirect_stdout(out):
        exit_code = _run(sim, ["--list"])
    assert exit_code == 0
    for scenario in sim.SCENARIOS:
        assert scenario in out.getvalue()


def test_requires_a_scenario_all_or_list(sim):
    with pytest.raises(SystemExit):
        _run(sim, [])


def _run(sim, argv):
    old_argv = sys.argv
    sys.argv = ["alert_simulator.py", *argv]
    try:
        return sim.main()
    finally:
        sys.argv = old_argv



@pytest.mark.parametrize("enabled", [False, True])
def test_graph_sync_opt_in(sim, monkeypatch, enabled):
    from unittest.mock import Mock
    import backend.graph_integration as integration

    response = Mock(status_code=202)
    response.json.return_value = {
        "incident_id": "inc-test",
        "alert_id": "alr-test",
    }

    post = Mock(return_value=response)
    sync = Mock()

    monkeypatch.setattr(sim.requests, "post", post)
    monkeypatch.setattr(integration, "sync_simulated_incident", sync)

    assert sim.send(
        "http://localhost:8000",
        "port_scan",
        1,
        sync_graph=enabled,
    )

    if enabled:
        payload = post.call_args.kwargs["json"]
        sync.assert_called_once_with(
            "inc-test", "alr-test", payload["event_id"]
        )
        assert post.call_args.kwargs["allow_redirects"] is False
    else:
        sync.assert_not_called()
        assert "allow_redirects" not in post.call_args.kwargs


def test_graph_sync_failure_is_reported(sim, monkeypatch, capsys):
    from unittest.mock import Mock
    import backend.graph_integration as integration

    response = Mock(status_code=202)
    response.json.return_value = {
        "incident_id": "inc-test",
        "alert_id": "alr-test",
    }

    monkeypatch.setattr(
        sim.requests, "post", Mock(return_value=response)
    )
    monkeypatch.setattr(
        integration,
        "sync_simulated_incident",
        Mock(side_effect=RuntimeError("private detail")),
    )

    assert not sim.send(
        "http://localhost:8000", "port_scan", 1,
        sync_graph=True,
    )

    output = capsys.readouterr()

    assert "202 accepted" in output.out
    assert "graph sync failed" in output.err
    assert "private detail" not in output.err


@pytest.mark.parametrize("status", [307, 400, 500])
def test_graph_sync_requires_accepted_alert(
    sim, monkeypatch, status
):
    from unittest.mock import Mock
    import backend.graph_integration as integration

    response = Mock(status_code=status, text="Rejected")
    sync = Mock()

    monkeypatch.setattr(
        sim.requests, "post", Mock(return_value=response)
    )
    monkeypatch.setattr(
        integration, "sync_simulated_incident", sync
    )

    assert not sim.send(
        "http://localhost:8000", "port_scan", 1,
        sync_graph=True,
    )

    sync.assert_not_called()


def test_graph_sync_rejects_remote_backend(sim, monkeypatch):
    from unittest.mock import Mock

    post = Mock()
    monkeypatch.setattr(sim.requests, "post", post)

    assert not sim.send(
        "https://example.com", "port_scan", 1,
        sync_graph=True,
    )

    post.assert_not_called()


def test_graph_sync_cli_rejects_remote_backend(sim):
    with pytest.raises(SystemExit) as exc:
        _run(sim, [
            "--scenario", "port_scan",
            "--base-url", "https://example.com",
            "--sync-graph",
        ])

    assert exc.value.code == 2
