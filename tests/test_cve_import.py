import os

import pytest

from threat_intel.cve_import import assertions, load_snapshot
from threat_intel.cwe_import import load_snapshot as load_cwe
from knowledge_graph import cve_cwe_stage as graph


def record():
    return {"dataType": "CVE_RECORD", "dataVersion": "5.1",
        "cveMetadata": {"cveId": "CVE-2021-44228", "state": "PUBLISHED"},
        "containers": {"cna": {"providerMetadata": {"orgId": "fixture-cna"},
            "problemTypes": [{"descriptions": [{"cweId": "CWE-20", "description": "fixture", "lang": "en"}]}]},
            "adp": [{"providerMetadata": {"orgId": "fixture-adp"},
                "problemTypes": [{"descriptions": [{"cweId": "CWE-79", "description": "fixture", "lang": "en"}]}]}]}}


def test_different_provider_claims_preserved_with_source_paths():
    rows = assertions(record(), "CVE-2021-44228", {"CWE-20"})
    assert [row["provider"]["orgId"] for row in rows] == ["fixture-cna", "fixture-adp"]
    assert [row["weakness_in_subset"] for row in rows] == [True, False]
    assert rows[1]["assertion_path"] == "/containers/adp/0/problemTypes/0/descriptions/0"


def test_prose_only_cwe_reference_is_not_inferred():
    data = record()
    data["containers"].pop("adp")
    data["containers"]["cna"]["problemTypes"] = [{"descriptions": [{"description": "CWE-89 SQL injection", "lang": "en"}]}]
    assert assertions(data, "CVE-2021-44228", {"CWE-89"}) == []


@pytest.mark.parametrize("change", ["identity", "state", "format", "weakness", "provider"])
def test_invalid_source_assertions_rejected(change):
    data = record()
    if change == "identity": data["cveMetadata"]["cveId"] = "CVE-2023-34362"
    elif change == "state": data["cveMetadata"]["state"] = "RESERVED"
    elif change == "format": data["dataVersion"] = "9.9"
    elif change == "weakness": data["containers"]["cna"]["problemTypes"][0]["descriptions"][0]["cweId"] = "n/a"
    else: data["containers"]["cna"]["providerMetadata"] = {}
    with pytest.raises(ValueError):
        assertions(data, "CVE-2021-44228", {"CWE-20"})


def test_rejected_record_produces_no_weakness_edges():
    data = record()
    data["cveMetadata"]["state"] = "REJECTED"
    assert assertions(data, "CVE-2021-44228", {"CWE-20"}) == []


def test_real_pinned_mappings_keep_adp_attribution_and_exclusions():
    snapshot = load_snapshot()
    rows = snapshot["weakness_assertions"]
    assert len(rows) == 4
    assert [row["cwe_id"] for row in rows if not row["weakness_in_subset"]] == ["CWE-400"]
    moveit = [row for row in rows if row["cve_id"] == "CVE-2023-34362"]
    assert len(moveit) == 1 and moveit[0]["cwe_id"] == "CWE-89"
    assert moveit[0]["container_path"].startswith("/containers/adp/")
    assert snapshot["approval_granted"] is False
    assert "perpetual" in snapshot["terms_of_use"]["html"].lower()


@pytest.mark.skipif(os.getenv("CYBERSOC_GRAPH_INTEGRATION") != "1", reason="Opt-in CVE/CWE graph")
def test_live_graph_idempotence_and_bounded_links():
    store = graph.connect(write=True)
    store.namespace = graph.NAMESPACE
    snapshot, cwe = load_snapshot(), load_cwe()
    try:
        first = graph.ingest(store, snapshot, cwe)
        assert first == graph.ingest(store, snapshot, cwe)
        assert (first["nodes"], first["relationships"], first["weakness_links_in_subset"]) == (9, 7, 3)
    finally:
        store.driver.close()
