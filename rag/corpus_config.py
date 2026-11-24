"""Server-owned corpus selection; the request JSON never controls it."""
import os
from pathlib import Path

from dotenv import load_dotenv


def selected_corpus():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    value = os.getenv("RETRIEVAL_CORPUS", "development")
    if value not in ("development", "official_attack20_1_preview"):
        raise ValueError("Unknown retrieval corpus configuration")
    return value


def require_development_corpus():
    if selected_corpus() != "development":
        raise ValueError("This evaluator records development-corpus metadata; disable official preview")
