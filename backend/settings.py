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

    # Investigations
    # Which runner to use: empty or "mock" (default), or "package.module:Name" (see backend/runner_loader.py).
    runner: Optional[str] = None
    mock_runner_delay: float = 0.6  # seconds between the mock runner's steps (so the live page can be watched)
    job_timeout_seconds: float = 120.0
    max_investigation_workers: int = 4

    # Sandbox execution (Step 7): simulated only, never a real device (agreement section 9).
    execution_timeout_seconds: float = 30.0
    max_execution_workers: int = 4

    # WebSocket
    ws_poll_seconds: float = 0.5  # how often a connection looks for new events
    # Extra browser origins allowed to open a WebSocket (comma separated). The page's own origin is always allowed.
    allowed_origins: str = ""

    @property
    def allowed_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]


def get_settings() -> Settings:
    return Settings()
