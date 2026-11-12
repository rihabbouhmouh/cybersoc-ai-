import json
from pathlib import Path

import pytest

from rag.attack_chunks import build, text_hash, SIZE, OVERLAP


def inputs():
    return [json.loads(Path(path).read_text(encoding="utf-8")) for path in
            ("datasets/attack_official_subset.json", "datasets/attack_snapshot_manifest.json")]


def test_all_official_text_can_be_reconstructed_without_gaps():
    snapshot, pin = inputs()
    package = build(snapshot, pin)
    for obj in snapshot["objects"]:
        rows = [c for c in package["chunks"] if c["stix_id"] == obj["id"]]
        full = obj["name"] + "\n\n" + obj["description"]
        assert rows[0]["start_character"] == 0
        assert rows[-1]["end_character"] == len(full)
        reconstructed = rows[0]["text"]
        for previous, current in zip(rows, rows[1:]):
            assert current["start_character"] == previous["end_character"] - OVERLAP
            assert previous["text"][-OVERLAP:] == current["text"][:OVERLAP]
            reconstructed += current["text"][OVERLAP:]
        assert reconstructed == full
        for row in rows:
            assert row["text"] == full[row["start_character"]:row["end_character"]]
            assert row["content_sha256"] == text_hash(row["text"])
            assert len(row["text"]) <= SIZE
            assert row["source_text_sha256"] == text_hash(full)
    assert package["license"] == snapshot["license"]
    assert package["approval_granted"] is False
    assert package["active_corpus_changed"] is False


def test_stable_ids_and_output_across_repeated_generation():
    snapshot, pin = inputs()
    first = build(snapshot, pin)
    assert first == build(snapshot, pin)
    assert first == json.loads(Path("datasets/attack_official_chunks.json").read_text(encoding="utf-8"))
    ids = [row["chunk_id"] for row in first["chunks"]]
    assert len(ids) == len(set(ids))


def test_tampered_official_description_rejected_before_chunking():
    snapshot, pin = inputs()
    snapshot["objects"][0]["description"] += "tampered"
    with pytest.raises(ValueError):
        build(snapshot, pin)


def test_reformatted_snapshot_keeps_canonical_pin_and_ids():
    snapshot, pin = inputs()
    formatted = json.loads(json.dumps(snapshot, sort_keys=True, indent=4))
    assert build(snapshot, pin) == build(formatted, pin)
