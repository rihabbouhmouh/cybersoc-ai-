import copy
import os

import pytest

from knowledge_graph import official_stage as stage
from rag.attack_embedding_check import verified_package


class FixtureStore:
    def __init__(self, package):
        techniques, chunks, edges, marker = stage.expected(package)
        self.nodes = [{"labels": [label], "properties": copy.deepcopy(row)} for label, rows in
                      (("AttackTechnique", techniques), ("AttackChunk", chunks), ("AttackSnapshot", [marker])) for row in rows]
        self.edges = [{**edge, "relationship": "HAS_CHUNK", "target_namespace": stage.NAMESPACE,
                       "properties": {}} for edge in edges]
        self.namespace = stage.NAMESPACE

    def _read(self, statement):
        return self.nodes if statement == stage.NODES else self.edges


def test_exact_staging_graph_verifies_without_writes():
    package = verified_package()
    result = stage.ingest(FixtureStore(package), package)
    assert (result["nodes"], result["relationships"]) == (33, 23)
    assert result["runtime_selected"] is False


@pytest.mark.parametrize("change", ["text", "edge", "namespace", "duplicate"])
def test_altered_graph_is_rejected_not_repaired(change):
    package = verified_package()
    store = FixtureStore(package)
    if change == "text": store.nodes[-2]["properties"]["text"] = "tampered"
    elif change == "edge": store.edges.pop()
    elif change == "namespace": store.edges[0]["target_namespace"] = "different"
    else: store.nodes.append(copy.deepcopy(store.nodes[0]))
    with pytest.raises(ValueError):
        stage.ingest(store, package)


@pytest.mark.skipif(os.getenv("CYBERSOC_GRAPH_INTEGRATION") != "1", reason="Opt-in local official Neo4j staging")
def test_live_official_stage_idempotent_ingestion():
    package = verified_package()
    store = stage.connect(write=True)
    store.namespace = stage.NAMESPACE
    try:
        assert stage.ingest(store, package) == stage.ingest(store, package)
    finally:
        store.driver.close()
