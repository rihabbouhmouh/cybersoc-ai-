"""Application factory. Run with:  uvicorn backend.main:app --reload"""
from datetime import timedelta
from typing import Optional

from fastapi import FastAPI, Request

from .api.v1 import router as v1_router
from .db.engine import DEFAULT_DEV_URL, is_memory_sqlite, make_engine
from .db.migrate import upgrade
from .db.seed import seed_demo
from .errors import CORRELATION_HEADER, clean_correlation_id, install_error_handlers
from .settings import Settings, get_settings
from .store import SqlStore

VERSION = "0.3.0"


def build_store(settings: Settings) -> SqlStore:
    """No DATABASE_URL: throw-away in-memory SQLite with demo data. Otherwise the real database,
    which must already be migrated (alembic upgrade head): the app refuses to start if it is not."""
    engine = make_engine(settings.database_url or DEFAULT_DEV_URL)
    store = SqlStore(engine)
    memory = is_memory_sqlite(engine)
    if memory:
        upgrade(engine)
    else:
        store.check_schema()
    if settings.seed_demo if settings.seed_demo is not None else memory:
        seed_demo(store, ttl=timedelta(hours=24))
    return store


def create_app(store: Optional[SqlStore] = None) -> FastAPI:
    app = FastAPI(
        title="CyberSOC AI API",
        version=VERSION,
        description="Contract-first REST API for the SOC assistant.",
    )
    app.state.store = store or build_store(get_settings())

    @app.middleware("http")
    async def correlation_middleware(request: Request, call_next):
        cid = clean_correlation_id(request.headers.get(CORRELATION_HEADER))
        request.state.correlation_id = cid
        response = await call_next(request)
        response.headers[CORRELATION_HEADER] = cid
        return response

    install_error_handlers(app)
    app.include_router(v1_router)

    # Kept from the first skeleton, used by simple health checks.
    @app.get("/", include_in_schema=False)
    def root():
        return {"project": "Intelligent Cybersecurity SOC Assistant", "status": "running"}

    @app.get("/health", include_in_schema=False)
    def legacy_health():
        return {"status": "healthy"}

    return app
