import json
from datetime import datetime, timezone

from rag.contracts import RetrievalRequest, RetrievalResult, EvidenceResult, Evidence
from rag.manifest import load_manifest
from rag.provenance import build_provenance
from rag.vector import load_seed


def setup_checks(monkeypatch, *, graph_failure=False):
    from threat_intel.contracts import EnrichmentRequest
    from threat_intel.service import IntelService
    class Store:
        def retrieve(self, req):
            doc = load_seed()[0]
            evidence = Evidence(evidence_id="status-test", source_type=doc.source_type,
                source_ref=doc.source_ref, text_excerpt=doc.text, score=.9,
                retrieved_at=datetime.now(timezone.utc), provenance=build_provenance(doc, load_manifest()))
            return RetrievalResult(**req.model_dump(), result=EvidenceResult(evidence=[evidence]))
    class Graph(Store):
        def retrieve(self, req):
            if graph_failure:
                raise ConnectionError("SECRET-CONNECTION-DETAILS")
            return super().retrieve(req)
    def tool(raw):
        req = RetrievalRequest.model_validate_json(raw)
        if req.mode == "no_rag":
            return RetrievalResult(**req.model_dump(), result=EvidenceResult(evidence=[])).model_dump_json()
        return Store().retrieve(req).model_dump_json()
    monkeypatch.setattr("rag.model_lock.verify_environment", lambda lock: None)
    monkeypatch.setattr("rag.model_lock.verify_files", lambda lock: None)
    monkeypatch.setattr("rag.vector.configured_store", lambda: Store())
    monkeypatch.setattr("knowledge_graph.store.configured_graph", lambda: Graph())
    monkeypatch.setattr("rag.tools.rag_tool", tool)
    monkeypatch.setattr("threat_intel.tools.threat_intelligence_tool", lambda raw:
        IntelService().lookup(EnrichmentRequest.model_validate_json(raw)).model_dump_json())


def test_status_can_check_all_components_without_live_services(monkeypatch):
    from rag.status import collect
    setup_checks(monkeypatch)
    result = collect()
    assert result["ready"] is True
    assert len(result["checks"]) == 7


def test_status_reports_failure_without_exposing_exception_and_continues(monkeypatch):
    from rag.status import collect
    setup_checks(monkeypatch, graph_failure=True)
    result = collect()
    assert result["ready"] is False
    assert len(result["checks"]) == 7
    assert "SECRET" not in json.dumps(result)
    assert next(row for row in result["checks"] if row["component"] == "graph_retrieval")["status"] == "failed"
