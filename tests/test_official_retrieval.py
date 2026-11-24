import os
from contextlib import closing

import pytest
from pydantic import ValidationError
from qdrant_client import QdrantClient

from rag.attack_embedding_check import verified_package
from rag.attack_index import ingest
from rag.contracts import RetrievalRequest, RetrievalFilters, EvidenceProvenance
from rag.official_retrieval import OfficialVectorStore, OfficialGraphStore, evidence
from rag.model_lock import lock_digest
from tests.test_vector import TestEmbedder


def request(**changes):
    return RetrievalRequest(**(dict(correlation_id="official-test", request_id="official-test",
        incident_id="local-demo", query="T1110 Brute Force", mode="vector", top_k=3,
        include_provenance=True) | changes))


def test_official_vector_filters_and_pending_provenance():
    package = verified_package()
    with closing(QdrantClient(":memory:")) as client:
        model = TestEmbedder()
        ingest(client, package, model)
        store = OfficialVectorStore(client, model)
        result = store.retrieve(request(filters=RetrievalFilters(source_refs=["T1110"])))
        assert result.result.evidence
        for row in result.result.evidence:
            assert row.source_ref == "T1110"
            assert row.provenance.content_kind == "official_attack_excerpt"
            assert row.provenance.review_status == "pending_source_review"
            assert row.provenance.reviewed_on is None
        assert store.retrieve(request(filters=RetrievalFilters(source_refs=[]))).result.evidence == []


def test_official_vector_fails_closed_after_tampering():
    from rag.attack_index import COLLECTION
    package = verified_package()
    with closing(QdrantClient(":memory:")) as client:
        model = TestEmbedder()
        ingest(client, package, model)
        client.set_payload(COLLECTION, {"text": "tampered"}, points=[package["chunks"][0]["chunk_id"]])
        with pytest.raises(ValueError):
            OfficialVectorStore(client, model).retrieve(request())


def test_official_provenance_cannot_claim_completed_review():
    package = verified_package()
    row = evidence(package["chunks"][0], 1., request(), package)
    data = row.provenance.model_dump()
    data.update(review_status="development_source_checked", reviewed_on="2026-11-14")
    with pytest.raises(ValidationError):
        EvidenceProvenance(**data)


def test_official_pending_date_survives_worker_null_omission():
    package = verified_package()
    row = evidence(package["chunks"][0], 1., request(), package)
    from rag.contracts import Evidence
    restored = Evidence.model_validate_json(row.model_dump_json(exclude_none=True))
    assert restored.provenance.reviewed_on is None
    assert restored.provenance.review_status == "pending_source_review"


def test_no_rag_remains_empty_in_preview(monkeypatch):
    from rag.service import retrieve
    monkeypatch.setenv("RETRIEVAL_CORPUS", "official_attack20_1_preview")
    assert retrieve(request(mode="no_rag")).result.evidence == []


def test_invalid_corpus_does_not_silently_select_development(monkeypatch):
    from rag.service import retrieve
    monkeypatch.setenv("RETRIEVAL_CORPUS", "mistyped")
    with pytest.raises(ValueError):
        retrieve(request())


def test_old_evaluators_cannot_mislabel_official_results(monkeypatch):
    from evaluation.retrieval import evaluate
    from evaluation.tool_latency import benchmark
    from evaluation.robustness import run as robustness
    from evaluation.abstention import run as abstention
    monkeypatch.setenv("RETRIEVAL_CORPUS", "official_attack20_1_preview")
    for evaluate_function in (evaluate, benchmark, robustness, abstention):
        with pytest.raises(ValueError):
            evaluate_function()


@pytest.mark.skipif(os.getenv("CYBERSOC_GRAPH_INTEGRATION") != "1", reason="Opt-in official graph preview")
def test_live_official_graph_lookup_and_filters():
    from knowledge_graph.store import connect
    store = connect()
    try:
        graph = OfficialGraphStore(store)
        result = graph.retrieve(request(mode="graph", filters=RetrievalFilters(source_refs=["T1110"])))
        assert result.result.evidence
        assert all(row.source_ref == "T1110" for row in result.result.evidence)
        # Only zero lexical overlap guarantees an empty result; this is not an abstention model.
        assert graph.retrieve(request(mode="graph", query="zzzxxyyq")).result.evidence == []
        assert graph.retrieve(request(mode="graph", filters=RetrievalFilters(source_types=[]))).result.evidence == []
    finally:
        store.driver.close()
