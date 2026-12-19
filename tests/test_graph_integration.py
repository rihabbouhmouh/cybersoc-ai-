"""Unit tests for the local synthetic graph integration."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend import graph_integration as integration
from backend.db import engine as engine_module
from backend import settings
from knowledge_graph import canonical_incidents


@pytest.fixture
def graph_env(monkeypatch):
    namespace = "student3_soc_rihab_demo_v1"

    monkeypatch.setenv(
        "NEO4J_INCIDENT_NAMESPACE", namespace
    )

    engine = Mock()
    engine.url.database = "cybersoc_integration"
    engine.url.host = "127.0.0.1"

    event = SimpleNamespace(
        source=SimpleNamespace(value="simulator"),
        event_id="evt-sim-test",
    )

    binding = SimpleNamespace(
        alert_id="alr-test",
        event=event,
    )

    snapshot = SimpleNamespace(alerts=[binding])

    graph = Mock()
    graph.namespace = namespace

    connect = Mock(return_value=graph)
    load = Mock(return_value=snapshot)
    make_engine = Mock(return_value=engine)

    monkeypatch.setattr(
        settings, "Settings",
        lambda: SimpleNamespace(database_url="mock")
    )

    monkeypatch.setattr(
        engine_module, "make_engine", make_engine
    )

    monkeypatch.setattr(
        integration, "SqlStore", Mock()
    )

    monkeypatch.setattr(
        integration, "load_incident_snapshot", load
    )

    monkeypatch.setattr(
        canonical_incidents,
        "connect_canonical_graph",
        connect,
    )

    return SimpleNamespace(
        engine=engine,
        event=event,
        snapshot=snapshot,
        graph=graph,
        connect=connect,
        load=load,
        make_engine=make_engine,
    )


def sync():
    return integration.sync_simulated_incident(
        "inc-test", "alr-test", "evt-sim-test"
    )


def test_sync_authorized_incident(graph_env):
    sync()

    graph_env.graph.ingest.assert_called_once_with(
        graph_env.snapshot
    )

    kwargs = graph_env.connect.call_args.kwargs

    assert kwargs["write"] is True

    policy = kwargs["authorize_write"]

    assert policy("ingest", "inc-test") is True
    assert policy("ingest", "inc-other") is False
    assert policy("schema", "inc-test") is False

    graph_env.graph.close.assert_called_once()
    graph_env.engine.dispose.assert_called_once()


def test_sync_rejects_wrong_namespace(
    graph_env, monkeypatch
):
    monkeypatch.setenv(
        "NEO4J_INCIDENT_NAMESPACE", "student3_soc_other"
    )

    with pytest.raises(ValueError, match="namespace"):
        sync()

    graph_env.make_engine.assert_not_called()
    graph_env.connect.assert_not_called()


@pytest.mark.parametrize(
    "field,value",
    [
        ("database", "cybersoc"),
        ("host", "remote.example.com"),
    ],
)
def test_sync_rejects_wrong_database(
    graph_env, field, value
):
    setattr(graph_env.engine.url, field, value)

    with pytest.raises(ValueError):
        sync()

    graph_env.connect.assert_not_called()
    graph_env.engine.dispose.assert_called_once()


def test_sync_rejects_non_simulator_source(graph_env):
    graph_env.event.source.value = "wazuh"

    with pytest.raises(ValueError, match="simulated"):
        sync()

    graph_env.connect.assert_not_called()


def test_sync_rejects_non_simulator_event_id(graph_env):
    graph_env.event.event_id = "evt-real-test"

    with pytest.raises(ValueError, match="simulated"):
        sync()

    graph_env.connect.assert_not_called()


def test_sync_rejects_identity_mismatch(graph_env):
    with pytest.raises(ValueError, match="identity"):
        integration.sync_simulated_incident(
            "inc-test", "alr-other", "evt-sim-test"
        )

    graph_env.connect.assert_not_called()


def test_sync_rejects_unexpected_graph_namespace(graph_env):
    graph_env.graph.namespace = "student3_soc_other"

    with pytest.raises(ValueError, match="namespace"):
        sync()

    graph_env.graph.ingest.assert_not_called()
    graph_env.graph.close.assert_called_once()
    graph_env.engine.dispose.assert_called_once()


def test_sync_closes_connections_on_failure(graph_env):
    graph_env.graph.ingest.side_effect = RuntimeError(
        "Neo4j unavailable"
    )

    with pytest.raises(RuntimeError):
        sync()

    graph_env.graph.close.assert_called_once()
    graph_env.engine.dispose.assert_called_once()
