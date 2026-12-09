import os
from pathlib import Path

import pytest
from pydantic import ValidationError

from knowledge_graph.incident_view import assemble, read_incident_graph, ROOTS, RELATIONSHIPS
from knowledge_graph.view_contracts import IncidentGraphBody, GraphEdge, GraphNode, IncidentGraphResult


def root():
    return {"labels": ["Alert"], "properties": {"id": "demo-alert-ssh", "synthetic": True, "password": "DO-NOT-EXPORT"}}


def edge():
    return {"source_labels": ["IP"], "source_properties": {"id": "203.0.113.10", "synthetic": True},
            "target_labels": ["Alert"], "target_properties": root()["properties"], "relation": "SOURCE_OF", "hop": 1}


def test_stable_topology_and_private_properties_not_exported():
    first = assemble("inc", "corr", [root()], [edge()])
    second = assemble("inc", "another-corr", [root()], [edge()])
    assert first.result == second.result
    assert first.result.edges[0].source == "ip:203.0.113.10"
    assert "DO-NOT-EXPORT" not in first.model_dump_json()
    assert len(first.result.nodes) == 2
    assert first.result.truncated is False


def test_truncation_never_creates_dangling_edges():
    result = assemble("inc", "corr", [root()], [edge()], max_nodes=1)
    assert result.result.truncated is True
    assert len(result.result.nodes) == 1 and result.result.edges == []


def test_limits_validated_before_database_calls():
    class NoDatabase:
        def _read(self, *args, **kwargs):
            pytest.fail("Invalid limits reached database")
    with pytest.raises(ValueError):
        read_incident_graph(NoDatabase(), "inc", "corr", max_nodes=999)


def test_duplicate_ids_and_dangling_edges_rejected_by_contract():
    node = GraphNode(id="alert:a", type="Alert", label="a")
    with pytest.raises(ValidationError):
        IncidentGraphBody(nodes=[node, node])
    with pytest.raises(ValidationError):
        IncidentGraphBody(nodes=[node], edges=[GraphEdge(id="e", source="alert:a", target="host:missing", type="TARGETS")])


def test_unknown_relationship_and_conflicting_entity_content_rejected():
    row = edge()
    row["relation"] = "DELETE"
    with pytest.raises(ValueError):
        assemble("inc", "corr", [root()], [row])
    row = edge()
    row["target_properties"] = {"id": "demo-alert-ssh", "synthetic": False}
    with pytest.raises(ValueError):
        assemble("inc", "corr", [root()], [row])


def test_fixture_contract_matches_topology_and_synthetic_warning():
    result = IncidentGraphResult.model_validate_json(Path("contracts/examples/incident_graph_result.json").read_text())
    assert len(result.result.nodes) == 7
    cve = next(node for node in result.result.nodes if node.type == "CVE")
    assert cve.data.synthetic is True and "Fictional" in cve.data.note


def test_backend_helper_closes_connection_on_failure(monkeypatch):
    from knowledge_graph import incident_view
    closed = []
    class Driver:
        def close(self):
            closed.append(True)
    store = type("Store", (), {"driver": Driver()})()
    monkeypatch.setattr(incident_view, "connect", lambda: store)
    def unavailable(*args, **kwargs):
        raise RuntimeError("database unavailable")
    monkeypatch.setattr(incident_view, "read_incident_graph", unavailable)
    with pytest.raises(RuntimeError):
        incident_view.get_incident_graph("incident", "correlation")
    assert closed == [True]


@pytest.mark.skipif(os.getenv("CYBERSOC_GRAPH_INTEGRATION") != "1", reason="Opt-in incident graph view")
def test_live_incident_scope_and_stable_ids():
    from knowledge_graph.store import connect
    store = connect()
    try:
        result = read_incident_graph(store, "demo-inc-ssh", "graph-view-test")
        ids = {node.data.entity_id for node in result.result.nodes}
        assert {"demo-alert-ssh", "demo-host-01", "203.0.113.10", "T1110", "T1021"} <= ids
        assert "demo-alert-phishing" not in ids and "demo-host-02" not in ids
        assert len(result.result.nodes) == 7 and len(result.result.edges) == 6
        assert result.result == read_incident_graph(store, "demo-inc-ssh", "new-correlation").result
        empty = read_incident_graph(store, "unknown-incident", "graph-view-test")
        assert empty.result.nodes == [] and empty.result.edges == []
        truncated = read_incident_graph(store, "demo-inc-ssh", "graph-view-test", max_nodes=2)
        assert truncated.result.truncated and len(truncated.result.nodes) <= 2
        assert read_incident_graph(store, "'); MATCH (n) DETACH DELETE n; --", "graph-view-test").result.nodes == []
    finally:
        store.driver.close()
