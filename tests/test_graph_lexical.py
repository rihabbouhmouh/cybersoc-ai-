from rag.graph_lexical import anchors, scores, select_chunks
import pytest


def obj(ref, name, description):
    return {"name": name, "description": description,
            "external_references": [{"source_name": "mitre-attack", "external_id": ref}]}


def test_description_tokens_find_source_without_matching_technique_name():
    objects = [obj("T0001", "First technique", "purple widgets collect bananas"),
               obj("T0002", "Second technique", "orange baskets contain apples")]
    assert anchors("bananas widgets", objects)[0]["source_ref"] == "T0001"
    assert anchors("zzzxxyy", objects) == []
    assert anchors("the and of", objects) == []


def test_explicit_ids_override_lexical_strength_and_names():
    objects = [obj("T0001", "First technique", "bananas"),
               obj("T0002", "Second technique", "apples")]
    result = anchors("T0002 First technique bananas", objects)
    assert result[0]["source_ref"] == "T0002"
    assert result[0]["score"] == 1.


def test_filters_apply_before_anchor_selection():
    objects = [obj("T0001", "First technique", "bananas"),
               obj("T0002", "Second technique", "bananas")]
    assert [row["source_ref"] for row in anchors("bananas", objects, ["T0002"])] == ["T0002"]
    assert anchors("bananas", objects, []) == []


def test_chunks_are_ranked_then_selected_across_sources():
    ranked = [{"source_ref": "T0001", "score": .7}, {"source_ref": "T0002", "score": .6}]
    chunks = [{"chunk_id": "a", "source_ref": "T0001", "text": "orange", "start_character": 0},
              {"chunk_id": "b", "source_ref": "T0001", "text": "banana", "start_character": 100},
              {"chunk_id": "c", "source_ref": "T0002", "text": "banana", "start_character": 0}]
    selected = select_chunks("banana", ranked, chunks, 3)
    assert [row[0]["chunk_id"] for row in selected] == ["b", "c", "a"]


def test_ranking_is_deterministic_when_input_order_changes():
    documents = {"T0002": "equal terms", "T0001": "equal terms"}
    assert scores("terms", documents) == scores("terms", dict(reversed(list(documents.items()))))
    objects = [obj(ref, "Example", "equal terms") for ref in documents]
    assert anchors("terms", objects) == anchors("terms", list(reversed(objects)))


def test_incidental_word_overlap_is_not_treated_as_calibrated_answerability():
    objects = [obj("T0001", "First technique", "unknown credentials")]
    result = anchors("unknown unrelated question", objects)
    assert result and 0 < result[0]["score"] < .75


def test_missing_graph_candidates_fail_closed(monkeypatch):
    from knowledge_graph import official_stage
    from rag.official_retrieval import OfficialGraphStore
    from rag.contracts import RetrievalRequest, RetrievalFilters
    monkeypatch.setattr(official_stage, "verify", lambda *args: None)
    class EmptyStore:
        def _read(self, *args, **kwargs):
            return []
    request = RetrievalRequest(correlation_id="lexical-test", request_id="lexical-test",
        incident_id="local-demo", query="T1110", mode="graph", top_k=1,
        filters=RetrievalFilters(source_refs=["T1110"]))
    with pytest.raises(ValueError, match="candidate set changed"):
        OfficialGraphStore(EmptyStore()).retrieve(request)
