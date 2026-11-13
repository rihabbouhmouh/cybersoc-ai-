"""Application factory. Run with:  uvicorn backend.main:app --reload"""
from typing import Optional

from fastapi import FastAPI, Request

from .api.v1 import router as v1_router
from .errors import CORRELATION_HEADER, clean_correlation_id, install_error_handlers
from .store import InMemoryStore

VERSION = "0.2.0"


def create_app(store: Optional[InMemoryStore] = None) -> FastAPI:
    app = FastAPI(
        title="CyberSOC AI API",
        version=VERSION,
        description="Contract-first REST API for the SOC assistant. Skeleton with an in-memory store.",
    )
    app.state.store = store or InMemoryStore.seeded()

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
