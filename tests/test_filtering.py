import hashlib
import json
import os
from contextlib import closing
from pathlib import Path

import pytest
from pydantic import ValidationError
from qdrant_client import QdrantClient

from rag.contracts import RetrievalRequest, RetrievalResult, RetrievalFilters
from rag.vector import VectorStore, load_seed
from rag.manifest import load_manifest, manifest_digest
from rag.provenance import build_provenance
from rag.hybrid import fuse, retrieve_hybrid
from rag.tools import rag_tool
from tests.test_vector import TestEmbedder


def request(**changes):
    return RetrievalRequest(**(dict(correlation_id="c", request_id="r", incident_id="i",
        query="password guessing", mode="vector", top_k=1) | changes))


def test_archived_result_keeps_exact_legacy_wire_shape():
    legacy = json.loads(Path("contracts/examples/retrieval_result.json").read_text())
    result = RetrievalResult.model_validate_json(json.dumps(legacy))
    assert json.loads(result.model_dump_json(exclude_none=True)) == legacy
    assert "filters" not in request().model_dump()
    assert "include_provenance" not in request().model_dump()


@pytest.mark.parametrize("filters", [{"source_types": ["unknown"]}, {"source_refs": [""]},
    {"source_types": ["mitre", "mitre"]},
    {"source_refs": ["T1110", "T1110"]}, {"source_refs": [str(i) for i in range(51)]},
    {"cypher": "MATCH (n) RETURN n"}, None])
def test_invalid_filter_contract(filters):
    with pytest.raises(ValidationError):
        request(filters=filters)


def test_vector_filter_is_applied_before_top_k_and_metadata_is_consistent():
    with closing(QdrantClient(":memory:")) as client:
        store = VectorStore(client, TestEmbedder())
        store.ingest(load_seed())
        # T1110 ranks first without a filter; post-filtering top-1 would lose T1486.
        result = store.retrieve(request(filters=RetrievalFilters(source_refs=["T1486"]), include_provenance=True))
        evidence = result.result.evidence[0]
        assert evidence.source_ref == "T1486"
        assert evidence.provenance.content_sha256 == hashlib.sha256(evidence.text_excerpt.encode()).hexdigest()
        assert evidence.provenance.manifest_sha256 == manifest_digest(load_manifest())
        assert evidence.provenance.validation_status == "manifest_matched"
        assert evidence.provenance.review_status == "development_source_checked"


@pytest.mark.parametrize("filters", [RetrievalFilters(source_types=["cve"]),
    RetrievalFilters(source_refs=[]), RetrievalFilters(source_types=[]),
    RetrievalFilters(source_refs=["unknown"]),
    RetrievalFilters(source_types=["cve"], source_refs=["T1110"]),
    RetrievalFilters(source_refs=["' OR 1=1 --"])])
def test_vector_filters_fail_closed_to_empty_without_broadening(filters):
    with closing(QdrantClient(":memory:")) as client:
        store = VectorStore(client, TestEmbedder())
        store.ingest(load_seed())
        assert store.retrieve(request(filters=filters)).result.evidence == []


def test_multiple_refs_are_or_and_type_dimension_is_and():
    filters = RetrievalFilters(source_types=["mitre"], source_refs=["T1110", "T1486"])
    with closing(QdrantClient(":memory:")) as client:
        store = VectorStore(client, TestEmbedder())
        store.ingest(load_seed())
        result = store.retrieve(request(top_k=5, filters=filters))
        assert {item.source_ref for item in result.result.evidence} == {"T1110", "T1486"}
        assert all("provenance" not in item.model_dump() for item in result.result.evidence)


def test_no_rag_tool_preserves_opt_in_flags_and_empty_filter():
    req = request(mode="no_rag", filters=RetrievalFilters(source_refs=[]), include_provenance=True)
    output = RetrievalResult.model_validate_json(rag_tool(req.model_dump_json()))
    assert output.filters.source_refs == []
    assert output.include_provenance is True
    assert output.result.evidence == []


def test_hybrid_rejects_branch_that_ignores_filter():
    from rag.contracts import EvidenceResult, Evidence
    from datetime import datetime, timezone
    def bad(req):
        item = Evidence(evidence_id="wrong", source_type="mitre", source_ref="T1566",
                        text_excerpt="wrong", score=.5, retrieved_at=datetime.now(timezone.utc))
        return RetrievalResult(**req.model_dump(), result=EvidenceResult(evidence=[item]))
    with pytest.raises(ValueError, match="violated filters"):
        retrieve_hybrid(request(mode="hybrid", filters=RetrievalFilters(source_refs=["T1110"])), bad, bad)


def test_provenance_conflict_cannot_be_silently_merged():
    from rag.contracts import Evidence
    from datetime import datetime, timezone
    doc = load_seed()[0]
    item = Evidence(evidence_id="same", source_type=doc.source_type, source_ref=doc.source_ref,
                    text_excerpt=doc.text, score=.9, retrieved_at=datetime.now(timezone.utc),
                    provenance=build_provenance(doc, load_manifest()))
    changed = item.model_copy(update={"provenance": item.provenance.model_copy(update={"corpus_version": "other"})})
    with pytest.raises(ValueError, match="Conflicting"):
        fuse([item], [changed], 1)


def test_bad_provenance_hash_and_url_are_rejected():
    data = build_provenance(load_seed()[0], load_manifest()).model_dump()
    from rag.contracts import EvidenceProvenance
    with pytest.raises(ValidationError):
        EvidenceProvenance(**(data | {"source_url": "javascript:alert(1)"}))
    from rag.contracts import Evidence
    from datetime import datetime, timezone
    doc = load_seed()[0]
    for changes in ({"content_sha256": "0" * 64}, {"source_url": "https://attack.mitre.org/techniques/T9999/"}):
        with pytest.raises(ValidationError):
            Evidence(evidence_id="example", source_type=doc.source_type, source_ref=doc.source_ref,
                     text_excerpt=doc.text, score=.8, retrieved_at=datetime.now(timezone.utc),
                     provenance=data | changes)


@pytest.mark.skipif(os.getenv("CYBERSOC_GRAPH_INTEGRATION") != "1", reason="Opt-in local Neo4j integration")
def test_live_graph_filter_applies_before_limit_and_preserves_provenance():
    from knowledge_graph.store import connect
    store = connect(write=True)
    store.namespace = "student3_graph_test_v1"
    try:
        store.ingest()
        req = request(mode="graph", incident_id="demo-inc-ssh", query="T1110", top_k=1,
                      filters=RetrievalFilters(source_refs=["T1021"]), include_provenance=True)
        result = store.retrieve(req)
        assert [item.source_ref for item in result.result.evidence] == ["T1021"]
        assert result.result.evidence[0].provenance.source_url.endswith("T1021/")
        assert not store.retrieve(req.model_copy(update={"filters": RetrievalFilters(source_types=["cve"])})).result.evidence
    finally:
        store.driver.close()
