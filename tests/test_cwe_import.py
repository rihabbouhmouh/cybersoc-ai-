import json
import os

import pytest

from threat_intel.cwe_import import select_record, load_lock, load_snapshot, fetch
from knowledge_graph import cwe_stage


def test_record_identity_and_status_are_validated():
    row = {"ID": "89", "Name": "Fixture name", "Description": "Fixture description", "Status": "Stable"}
    assert select_record({"Weaknesses": [row]}, "89") == row
    for change in ({"ID": "79"}, {"Status": "Deprecated"}, {"Description": ""}):
        with pytest.raises(ValueError):
            select_record({"Weaknesses": [{**row, **change}]}, "89")
    with pytest.raises(ValueError):
        select_record({"Weaknesses": [row, row]}, "89")


def test_snapshot_preserves_source_status_terms_and_version():
    snapshot = load_snapshot()
    assert len(snapshot["records"]) == 6
    assert snapshot["version"]["ContentVersion"] == load_lock()["content_version"]
    assert "Terms of Use" in snapshot["terms_of_use"]["html"]
    assert snapshot["review_status"] == "pending" and snapshot["approval_granted"] is False
    assert next(row["record"]["Status"] for row in snapshot["records"] if row["source_ref"] == "CWE-502") == "Draft"


def test_graph_edges_are_only_declared_in_subset_childof_links():
    snapshot = load_snapshot()
    nodes, edges = cwe_stage.expected(snapshot)
    assert len(nodes) == 7
    assert edges
    known = {row["source_ref"] for row in snapshot["records"]}
    for edge in edges:
        assert edge["source"] in known and edge["target"] in known
        assert edge["relationship"] == "CHILD_OF"


def test_corrupted_cached_source_is_not_overwritten_or_fetched(tmp_path, monkeypatch):
    (tmp_path / "version.json").write_text("tampered")
    import httpx
    original = httpx.Client
    def fail(request):
        pytest.fail("Corrupted cache must not trigger network repair")
    monkeypatch.setattr("threat_intel.cwe_import.httpx.Client", lambda **kwargs: original(
        transport=httpx.MockTransport(fail), **kwargs))
    with pytest.raises(ValueError):
        fetch(tmp_path)
    assert (tmp_path / "version.json").read_text() == "tampered"


def test_modified_snapshot_rejected_by_pin(tmp_path, monkeypatch):
    from threat_intel import cwe_import
    root = tmp_path / "datasets"
    root.mkdir()
    snapshot = load_snapshot()
    snapshot["records"][0]["record"]["Description"] += "tampered"
    (root / "cwe_official_subset.json").write_text(json.dumps(snapshot))
    (root / "cwe_snapshot_manifest.json").write_bytes((cwe_import.ROOT / "datasets/cwe_snapshot_manifest.json").read_bytes())
    monkeypatch.setattr(cwe_import, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="pin mismatch"):
        cwe_import.load_snapshot()


@pytest.mark.skipif(os.getenv("CYBERSOC_GRAPH_INTEGRATION") != "1", reason="Opt-in CWE graph staging")
def test_live_cwe_graph_is_idempotent():
    snapshot = load_snapshot()
    store = cwe_stage.connect(write=True)
    store.namespace = cwe_stage.NAMESPACE
    try:
        first = cwe_stage.ingest(store, snapshot)
        assert first["nodes"] == 7
        assert cwe_stage.ingest(store, snapshot) == first
    finally:
        store.driver.close()
