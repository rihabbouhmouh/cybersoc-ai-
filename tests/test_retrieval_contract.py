import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from rag.contracts import Evidence, RetrievalRequest, RetrievalResult
from rag.service import retrieve


def request(**changes):
    data = dict(schema_version="1.0", correlation_id="corr-7c1",
                request_id="ret-001", incident_id="inc-001",
                query="SSH brute force mitigation", mode="no_rag", top_k=5)
    return RetrievalRequest(**(data | changes))


def test_no_rag_preserves_identity_and_returns_no_evidence():
    result = retrieve(request(trace_id="trace-1"))
    assert result.result.evidence == []
    assert result.request_id == "ret-001"
    assert result.trace_id == "trace-1"
    assert RetrievalResult.model_validate_json(result.model_dump_json()) == result


@pytest.mark.parametrize("changes", [{"mode": "hybrid_rag"}, {"top_k": 0},
                                     {"top_k": 51}, {"query": ""},
                                     {"schema_version": "2.0"}, {"cypher": "MATCH (n) RETURN n"}])
def test_invalid_requests(changes):
    with pytest.raises(ValidationError):
        request(**changes)


@pytest.mark.parametrize("mode", ["vector", "graph", "hybrid"])
def test_unimplemented_modes_fail_explicitly(mode):
    with pytest.raises(NotImplementedError):
        retrieve(request(mode=mode))


def test_agreement_example():
    data = json.loads(Path("contracts/examples/retrieval_result.json").read_text())
    assert len(RetrievalResult.model_validate_json(json.dumps(data)).result.evidence) == 1
    data["result"]["evidence"][0]["retrieved_at"] = "2026-10-10T21:00:05"
    with pytest.raises(ValidationError):
        RetrievalResult.model_validate_json(json.dumps(data))
