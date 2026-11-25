"""Settings from environment variables, or from backend/.env (never committed)."""
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="backend/.env", extra="ignore")

    # postgresql+psycopg://user:password@localhost:5432/dbname
    # Unset: a throw-away in-memory SQLite database with demo data (nothing to install).
    database_url: Optional[str] = None
    # Load the demo incident at start. Default: yes for the in-memory database, no otherwise.
    seed_demo: Optional[bool] = None


def get_settings() -> Settings:
    return Settings()
