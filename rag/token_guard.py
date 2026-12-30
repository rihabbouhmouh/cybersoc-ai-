"""Reject over-limit inputs before embeddings, without changing model tokenizers."""


class TokenGuard:
    def __init__(self, tokenizer, limit):
        if type(limit) is not int or not 1 <= limit <= 8192:
            raise ValueError("Invalid embedding token limit")
        self.tokenizer, self.limit = tokenizer, limit
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()

    @classmethod
    def from_runtime_tokenizer(cls, tokenizer):
        from tokenizers import Tokenizer
        configuration = tokenizer.truncation
        if not configuration or "max_length" not in configuration:
            raise ValueError("Pinned embedding tokenizer has no configured token limit")
        # Clone: the model's tokenizer must retain its own padding/batch settings.
        return cls(Tokenizer.from_str(tokenizer.to_str()), configuration["max_length"])

    def validate(self, texts):
        for text in texts:
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Embedding input must be nonempty text")
            count = len(self.tokenizer.encode(text, add_special_tokens=True).ids)
            if count > self.limit:
                raise ValueError("Embedding input exceeds the pinned token limit; shorten the query or chunk the source")
