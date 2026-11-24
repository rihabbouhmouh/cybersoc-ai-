"""Shared server-configured Qdrant connection for local and authenticated stacks."""
import os

from qdrant_client import QdrantClient


def configured_client(timeout=5):
    key = os.getenv("QDRANT_API_KEY", "").strip() or None
    return QdrantClient(url=os.getenv("QDRANT_URL", "http://localhost:6333"),
                        api_key=key, timeout=timeout)
