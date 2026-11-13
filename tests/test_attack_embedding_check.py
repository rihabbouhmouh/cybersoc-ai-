import copy

import pytest

from rag import attack_embedding_check as preflight


class FakeTokenizer:
    def __init__(self):
        self.truncated = True
        self.padded = True

    def no_truncation(self):
        self.truncated = False

    def no_padding(self):
        self.padded = False

    def encode(self, text, add_special_tokens):
        assert not self.truncated and not self.padded
        assert add_special_tokens is True
        return type("Encoding", (), {"ids": list(range(len(text) + 2))})()


def test_counts_untruncated_input_and_special_tokens():
    rows = preflight.count_tokens({"chunks": [dict(chunk_id="id", source_ref="T1110",
        text="abc", content_sha256="fixture")]}, FakeTokenizer(), 4)
    assert rows[0]["tokens_including_special"] == 5
    assert rows[0]["fits_model_limit"] is False


def test_exact_boundary_fits():
    rows = preflight.count_tokens({"chunks": [dict(chunk_id="id", source_ref="T1110",
        text="abc", content_sha256="fixture")]}, FakeTokenizer(), 5)
    assert rows[0]["fits_model_limit"] is True


def test_changed_chunk_package_rejected(monkeypatch):
    original_parse = preflight.parse
    def changed_parse(raw):
        result = original_parse(raw)
        if "chunks" in result:
            result = copy.deepcopy(result)
            result["chunks"][0]["text"] += "tampered"
        return result
    monkeypatch.setattr(preflight, "parse", changed_parse)
    with pytest.raises(ValueError):
        preflight.verified_package()


def test_empty_package_not_successful():
    with pytest.raises(ValueError):
        preflight.count_tokens({"chunks": []}, FakeTokenizer(), 512)


@pytest.mark.parametrize("limit", [0, 8193, True, 512.0])
def test_invalid_limit_rejected(limit):
    with pytest.raises(ValueError):
        preflight.count_tokens({"chunks": []}, FakeTokenizer(), limit)
