import copy
import os

import pytest

from rag.attack_relationships import extract, load_snapshot, LIMIT
from rag.attack_embedding_check import verified_package
from knowledge_graph import malware_stage as graph
from tests.test_attack_import import technique


def bundle(count=1):
    parent = technique()
    objects = [parent]
    for index in range(1, count + 1):
        ref = f"S{index:04d}"
        obj = {"id": f"malware--fixture-{index}", "type": "malware", "spec_version": "2.1",
            "name": f"Fixture malware {index}", "description": "Public synthetic test data",
            "modified": "2026-01-01T00:00:00Z", "external_references": [
                {"source_name": "mitre-attack", "external_id": ref,
                 "url": f"https://attack.mitre.org/software/{ref}/"}]}
        relation = {"id": f"relationship--fixture-{index}", "type": "relationship", "spec_version": "2.1",
            "relationship_type": "uses", "source_ref": obj["id"], "target_ref": parent["id"],
            "description": "Original relationship statement", "modified": "2026-01-01T00:00:00Z"}
        objects.extend([obj, relation])
    return {"type": "bundle", "objects": objects}


def test_selection_is_bounded_reproducible_and_preserves_stix():
    data = bundle(LIMIT + 3)
    original = copy.deepcopy(data)
    selected = extract(data, ["T1110"])
    assert len(selected["malware"]) == LIMIT
    assert selected["eligible_malware_count"] == LIMIT + 3
    assert selected["relationships"][0] in data["objects"]
    data["objects"].reverse()
    assert extract(data, ["T1110"]) == selected
    data["objects"].reverse()
    assert data == original


@pytest.mark.parametrize("where", ["malware", "relationship"])
def test_revoked_objects_are_not_imported(where):
    data = bundle(2)
    data["objects"][1 if where == "malware" else 2]["revoked"] = True
    result = extract(data, ["T1110"])
    assert len(result["malware"]) == 1
    assert result["malware"][0]["id"] == "malware--fixture-2"


@pytest.mark.parametrize("change", ["dangling", "wrong_url", "duplicate", "bad_version"])
def test_invalid_relationship_inputs_rejected(change):
    data = bundle()
    if change == "dangling": data["objects"][2]["source_ref"] = "malware--missing"
    elif change == "wrong_url": data["objects"][1]["external_references"][0]["url"] = "https://example.invalid/"
    elif change == "duplicate": data["objects"].append(copy.deepcopy(data["objects"][1]))
    else: data["objects"][2]["spec_version"] = "2.0"
    with pytest.raises(ValueError):
        extract(data, ["T1110"])


def test_snapshot_is_pinned_bounded_and_review_pending():
    snapshot = load_snapshot()
    assert len(snapshot["malware"]) == 20
    assert len(snapshot["relationships"]) == 20
    assert snapshot["approval_granted"] is False
    assert snapshot["active_corpus_changed"] is False


@pytest.mark.skipif(os.getenv("CYBERSOC_GRAPH_INTEGRATION") != "1", reason="Opt-in local malware staging graph")
def test_live_graph_idempotence_and_verified_association_query():
    store = graph.connect(write=True)
    store.namespace = graph.NAMESPACE
    package, snapshot = verified_package(), load_snapshot()
    try:
        first = graph.ingest(store, package, snapshot)
        assert first == graph.ingest(store, package, snapshot)
        assert (first["nodes"], first["relationships"]) == (53, 43)
        result = graph.neighbors(store, package, snapshot, "S0009")
        assert result["association_count"] == 1
        assert result["associations"][0]["technique_id"] == "T1566"
        assert graph.neighbors(store, package, snapshot, "S9999")["associations"] == []
        with pytest.raises(ValueError):
            graph.neighbors(store, package, snapshot, "MATCH (n) DETACH DELETE n")
    finally:
        store.driver.close()
