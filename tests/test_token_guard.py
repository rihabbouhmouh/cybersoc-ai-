import os

import pytest

from rag.token_guard import TokenGuard
from rag.vector import Embedder


class TokenizerFixture:
    def no_truncation(self):
        self.truncation_disabled = True

    def no_padding(self):
        self.padding_disabled = True

    def encode(self, text, add_special_tokens):
        assert self.truncation_disabled and self.padding_disabled and add_special_tokens
        return type("Encoding", (), {"ids": [0] * (len(text.split()) + 2)})()


def test_limit_counts_special_tokens_and_validates_entire_batch():
    guard = TokenGuard(TokenizerFixture(), 5)
    guard.validate(["one two three"])
    with pytest.raises(ValueError, match="exceeds"):
        guard.validate(["one", "one two three four"])


@pytest.mark.parametrize("value", ["", "   ", None, 7])
def test_invalid_inputs_rejected(value):
    with pytest.raises(ValueError):
        TokenGuard(TokenizerFixture(), 512).validate([value])


def test_overlong_query_and_document_batch_do_not_reach_inference():
    class ForbiddenInference:
        def passage_embed(self, texts):
            pytest.fail("Batch reached inference before token validation")

        def query_embed(self, text):
            pytest.fail("Query reached inference before token validation")
    embedder = Embedder.__new__(Embedder)
    embedder.model = ForbiddenInference()
    embedder.token_guard = TokenGuard(TokenizerFixture(), 3)
    with pytest.raises(ValueError):
        embedder.query("one two")
    with pytest.raises(ValueError):
        embedder.documents(iter(["one", "one two"]))


@pytest.mark.skipif(os.getenv("CYBERSOC_EMBEDDING_INTEGRATION") != "1", reason="Opt-in pinned tokenizer integration")
def test_real_pinned_boundary_without_mutating_runtime_tokenizer():
    embedder = Embedder()
    before = embedder.model.model.tokenizer.to_str()
    assert embedder.token_guard.limit == 512
    assert len(embedder.query("hello " * 510)) == 384
    with pytest.raises(ValueError, match="exceeds"):
        embedder.query("hello " * 511)
    with pytest.raises(ValueError, match="exceeds"):
        embedder.documents(["valid passage", "hello " * 511])
    assert embedder.model.model.tokenizer.to_str() == before
