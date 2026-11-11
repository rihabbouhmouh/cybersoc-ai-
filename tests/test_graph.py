import hashlib
import os
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import ValidationError

from knowledge_graph.store import GraphStore, IncidentFixture, SCHEMA_VERSION, anchors, load_fixture
from rag.contracts import RetrievalRequest
from rag.vector import load_seed
from rag.vector import INDEX_VERSION
from rag.manifest import load_manifest, manifest_digest


def request(**changes):
    return RetrievalRequest(**(dict(correlation_id="corr-test", request_id="ret-test",
        incident_id="local-demo", query="password guessing", mode="graph", top_k=3) | changes))


def test_graph_anchors_are_values_not_cypher():
    ids, terms = anchors("T1110 '); MATCH (n) DETACH DELETE n; -- password guessing", ["password guessing", "rdp"])
    assert ids == ["T1110"]
    assert terms == ["password guessing"]
    assert anchors("hardpoint", ["rdp"]) == ([], [])


def test_fixture_uses_only_documentation_ip_addresses():
    data = load_fixture().incidents[0].model_dump()
    with pytest.raises(ValidationError):
        IncidentFixture(**(data | {"source_ip": "8.8.8.8"}))


class FakeStore(GraphStore):
    def __init__(self, initialized=True, tampered=False):
        super().__init__(None)
        self.calls = []
        self.initialized, self.tampered = initialized, tampered

    def _read(self, text, **params):
        from knowledge_graph.store import READY, TERM_LIST, SEARCH
        self.calls.append((text, params))
        if text == READY:
            manifest = load_manifest()
            return [{"version": SCHEMA_VERSION, "manifest_sha256": manifest_digest(manifest),
                     "corpus_sha256": manifest.corpus_sha256,
                     "fixture_sha256": manifest.graph_fixture_sha256}] if self.initialized else []
        if text == TERM_LIST:
            return [{"term": term, "technique": ref} for ref, terms in load_fixture().terms.items() for term in terms]
        assert text == SEARCH
        doc = load_seed()[0]
        return [{"technique": {**doc.model_dump(), "evidence_id": str(uuid5(NAMESPACE_URL, f"{INDEX_VERSION}:{doc.source_url}")),
                 "content_sha256": "bad" if self.tampered else hashlib.sha256(doc.text.encode()).hexdigest()}, "score": .8}]


def test_graph_evidence_and_request_identity():
    store = FakeStore()
    req = request(query="password guessing ' MATCH (x) DELETE x")
    result = store.retrieve(req)
    assert result.request_id == req.request_id
    assert result.result.evidence[0].source_ref == "T1110"
    assert result.result.evidence[0].score == .8
    cypher, params = store.calls[-1]
    assert req.query not in cypher
    assert params["terms"] == ["password guessing"]
    assert params["incident_id"] == req.incident_id


def test_missing_graph_initialization_fails_explicitly():
    with pytest.raises(RuntimeError, match="not initialized"):
        FakeStore(initialized=False).retrieve(request())


def test_tampered_graph_evidence_fails():
    with pytest.raises(ValueError, match="hash mismatch"):
        FakeStore(tampered=True).retrieve(request())


def test_stale_graph_marker_fails():
    from knowledge_graph.store import READY
    class Stale(FakeStore):
        def _read(self, text, **params):
            result = super()._read(text, **params)
            if text == READY:
                result[0]["manifest_sha256"] = "stale"
            return result
    with pytest.raises(ValueError, match="stale"):
        Stale().retrieve(request())


def test_modified_graph_lookup_link_fails():
    from knowledge_graph.store import TERM_LIST
    class Changed(FakeStore):
        def _read(self, text, **params):
            result = super()._read(text, **params)
            if text == TERM_LIST:
                result[0]["technique"] = "T9999"
            return result
    with pytest.raises(ValueError, match="lookup links"):
        Changed().retrieve(request())


def test_graph_service_propagates_dependency_errors(monkeypatch):
    from rag.service import retrieve
    class Unavailable:
        def retrieve(self, req):
            raise TimeoutError("test outage")
    monkeypatch.setattr("knowledge_graph.store.configured_graph", lambda: Unavailable())
    with pytest.raises(TimeoutError):
        retrieve(request())


@pytest.mark.skipif(os.getenv("CYBERSOC_GRAPH_INTEGRATION") != "1", reason="Opt-in local Neo4j integration")
def test_live_neo4j_idempotence_and_incident_traversal():
    from knowledge_graph.store import connect
    store = connect(write=True)
    store.namespace = "student3_graph_test_v1"
    try:
        first = store.ingest()
        assert store.ingest() == first
        assert next(row["count"] for row in first["nodes"] if row["label"] == "Technique") == 9
        result = store.retrieve(request(incident_id="demo-inc-ssh", query="Investigate this incident"))
        assert {e.source_ref for e in result.result.evidence} == {"T1110", "T1021"}
        assert not store.retrieve(request(query="unmatchedzebra")).result.evidence
        assert [e.source_ref for e in store.retrieve(request(query="T1486")).result.evidence] == ["T1486"]
    finally:
        store.driver.close()
