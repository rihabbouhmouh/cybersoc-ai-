"""Application factory. Run with:  uvicorn backend.main:app --reload"""
import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Optional

from fastapi import FastAPI, Request

from contracts.events import EVENT_SCHEMAS
from contracts.models import WsEvent

from .api.v1 import router as v1_router
from .api.ws import router as ws_router
from .db.engine import DEFAULT_DEV_URL, is_memory_sqlite, make_engine
from .db.migrate import upgrade
from .db.seed import seed_demo
from .errors import CORRELATION_HEADER, clean_correlation_id, install_error_handlers
from .executor_service import ExecutionService
from .jobs import InvestigationService
from .runner import InvestigationRunner
from .runner_loader import load_runner
from .sandbox import ActionExecutor, SandboxExecutor
from .settings import Settings, get_settings
from .store import SqlStore

VERSION = "0.4.0"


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


def _event_schemas() -> dict:
    """WebSockets are not part of OpenAPI, so the event messages are added by hand. That lets the
    frontend generate its TypeScript types for them, like for the REST API."""
    out: dict = {}
    for name, model in {"WsEvent": WsEvent, **EVENT_SCHEMAS}.items():
        schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
        out.update(schema.pop("$defs", {}))
        out[name] = schema
    return out


def create_app(store: Optional[SqlStore] = None, *, runner: Optional[InvestigationRunner] = None,
               executor: Optional[ActionExecutor] = None, inline_jobs: bool = False,
               settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or get_settings()
    store = store or build_store(settings)
    jobs = InvestigationService(
        store, runner or load_runner(settings.runner, mock_step_delay=settings.mock_runner_delay), inline=inline_jobs,
        max_workers=settings.max_investigation_workers, timeout_seconds=settings.job_timeout_seconds)
    # inline_jobs also drives the sandbox executor: tests want both synchronous, in the same thread.
    executions = ExecutionService(
        store, executor or SandboxExecutor(), inline=inline_jobs,
        max_workers=settings.max_execution_workers, timeout_seconds=settings.execution_timeout_seconds)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await asyncio.to_thread(jobs.recover_interrupted)  # jobs a previous run never finished
        await asyncio.to_thread(executions.recover_interrupted)  # sandbox executions a previous run never finished
        yield
        jobs.shutdown()
        executions.shutdown()

    app = FastAPI(title="CyberSOC AI API", version=VERSION, lifespan=lifespan,
                  description="Contract-first REST API for the SOC assistant, plus a WebSocket for live events.")
    app.state.store, app.state.jobs, app.state.executions, app.state.settings = store, jobs, executions, settings

    @app.middleware("http")
    async def correlation_middleware(request: Request, call_next):
        cid = clean_correlation_id(request.headers.get(CORRELATION_HEADER))
        request.state.correlation_id = cid
        response = await call_next(request)
        response.headers[CORRELATION_HEADER] = cid
        return response

    install_error_handlers(app)
    app.include_router(v1_router)
    app.include_router(ws_router)

    original_openapi = app.openapi

    def openapi_with_events() -> dict:
        schema = original_openapi()
        components = schema.setdefault("components", {}).setdefault("schemas", {})
        for name, value in _event_schemas().items():
            components.setdefault(name, value)
        return schema

    app.openapi = openapi_with_events  # type: ignore[method-assign]

    # Kept from the first skeleton, used by simple health checks.
    @app.get("/", include_in_schema=False)
    def root():
        return {"project": "Intelligent Cybersecurity SOC Assistant", "status": "running"}

    @app.get("/health", include_in_schema=False)
    def legacy_health():
        return {"status": "healthy"}

    return app
