import pytest

from rag import qdrant_connection


@pytest.mark.parametrize("key,expected", [(None, None), ("", None), ("  ", None), ("test-key", "test-key")])
def test_optional_api_key_is_forwarded_without_changing_unauthenticated_setup(monkeypatch, key, expected):
    if key is None:
        monkeypatch.delenv("QDRANT_API_KEY", raising=False)
    else:
        monkeypatch.setenv("QDRANT_API_KEY", key)
    monkeypatch.setenv("QDRANT_URL", "http://localhost:16333")
    monkeypatch.setattr(qdrant_connection, "QdrantClient", lambda **kwargs: kwargs)
    result = qdrant_connection.configured_client(timeout=7)
    assert result == {"url": "http://localhost:16333", "api_key": expected, "timeout": 7}
