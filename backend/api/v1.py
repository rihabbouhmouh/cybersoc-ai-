"""REST API v1 (agreement section 5). Prefix: /api/v1."""
import logging
import pathlib
from datetime import datetime, timezone
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from contracts.models import (
    ActionDecision,
    AlertEvent,
    DecisionType,
    ErrorCode,
    ErrorResponse,
    Incident,
    IncidentStatus,
    Severity,
)

from .. import analytics, chat_service, gate, incident_report, notifications
from ..auth import User, create_access_token, get_current_user, require_roles, verify_password
from ..errors import ApiError
from ..executor_service import ExecutionService
from ..jobs import InvestigationService
from ..settings import Settings
from ..store import SqlStore
from .models import (
    ActionList,
    ActionView,
    AlertAccepted,
    AnalyticsOverview,
    AnalyticsPeriod,
    ChatRequest,
    ChatResponse,
    CurrentUser,
    EvaluationResultContent,
    EvaluationResultFile,
    EvaluationResultsList,
    EventPage,
    EvidenceList,
    HealthResponse,
    IncidentGraph,
    IncidentPage,
    InvestigationJob,
    InvestigationReview,
    InvestigationStart,
    JobAccepted,
    LoginRequest,
    LoginResponse,
    NotificationInbox,
    NotificationReadRequest,
    WsTicket,
)

router = APIRouter(prefix="/api/v1")
logger = logging.getLogger("soc.graph")

ERRORS = {code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 429, 500)}
IdParam = Annotated[str, Path(min_length=1, max_length=200)]

# evaluation/results/: experiment-summary source files (agreement section 5). Repo root is three
# levels up from this file (backend/api/v1.py -> backend/api -> backend -> repo root).
EVALUATION_RESULTS_DIR = pathlib.Path(__file__).resolve().parents[2] / "evaluation" / "results"
EVALUATION_RESULT_KIND = {"json": "json", "csv": "csv", "md": "md"}
EVALUATION_RESULT_MAX_BYTES = 5 * 1024 * 1024  # defensive cap; current files are a few KB each


def get_store(request: Request) -> SqlStore:
    return request.app.state.store


def get_jobs(request: Request) -> InvestigationService:
    return request.app.state.jobs


def get_executions(request: Request) -> ExecutionService:
    return request.app.state.executions


def correlation_id(request: Request) -> str:
    return request.state.correlation_id


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


@router.post("/auth/login", response_model=LoginResponse, responses=ERRORS,
             summary="Exchange a username/password for a JWT access token")
def login(
    body: LoginRequest,
    store: SqlStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
    cid: str = Depends(correlation_id),
):
    record = store.get_user_by_username(body.username)
    # Same error either way: do not reveal whether the username exists.
    invalid = ApiError(401, ErrorCode.UNAUTHENTICATED, "Incorrect username or password")
    if record is None:
        raise invalid
    user_id, password_hash, role, is_active = record
    if not is_active or not verify_password(body.password, password_hash):
        raise invalid
    token, expires_in = create_access_token(user_id, settings)
    return LoginResponse(correlation_id=cid, access_token=token, expires_in_seconds=expires_in,
                         user_id=user_id, role=role)


@router.get("/auth/me", response_model=CurrentUser, responses=ERRORS,
            summary="Who the current access token belongs to, and their current role")
def get_me(user: User = Depends(get_current_user), cid: str = Depends(correlation_id)):
    return CurrentUser(correlation_id=cid, user_id=user.id, role=user.role)


@router.post("/chat", response_model=ChatResponse,
             responses={**ERRORS, 503: {"model": ErrorResponse}},
             summary="Ask the read-only SOC assistant")
def chat(body: ChatRequest, store: SqlStore = Depends(get_store),
         user: User = Depends(get_current_user), cid: str = Depends(correlation_id)):
    require_roles(user, {"analyst", "admin"})
    context = chat_service.incident_context(store, body.incident_id)
    answer = chat_service.answer_question(body.question, context)
    return ChatResponse(correlation_id=cid, answer=answer, model_id=chat_service.MODEL_ID,
                        incident_id=body.incident_id)


@router.post("/alerts", status_code=202, response_model=AlertAccepted, responses=ERRORS,
             summary="Ingest a validated alert")
def ingest_alert(event: AlertEvent, store: SqlStore = Depends(get_store)):
    # Not behind get_current_user: the caller here is the Wazuh webhook / alert simulator, a
    # service actor with no SOC-user account, not an analyst. See agreement section 9 for its own
    # (separate) authentication, out of scope for Step 8.
    alert_id, incident_id, _created = store.add_alert(event)
    return AlertAccepted(correlation_id=event.correlation_id, trace_id=event.trace_id,
                         alert_id=alert_id, incident_id=incident_id)


@router.get("/incidents", response_model=IncidentPage, responses=ERRORS,
            summary="List incidents (filters and cursor paging)")
def list_incidents(
    status: Optional[IncidentStatus] = None,
    severity: Optional[Severity] = None,
    limit: int = Query(20, ge=1, le=100),
    cursor: Optional[str] = Query(None, pattern=r"^\d{1,9}$", description="Opaque; pass back next_cursor"),
    store: SqlStore = Depends(get_store),
    user: User = Depends(get_current_user),
    cid: str = Depends(correlation_id),
):
    offset = int(cursor) if cursor else 0
    items, next_cursor = store.list_incidents(status, severity, offset, limit)
    return IncidentPage(correlation_id=cid, items=items, next_cursor=next_cursor)


@router.get("/notifications", response_model=NotificationInbox, responses=ERRORS,
            summary="Latest 30 incident notifications for the signed-in account")
def notification_inbox(
    store: SqlStore = Depends(get_store),
    user: User = Depends(get_current_user),
    cid: str = Depends(correlation_id),
):
    return notifications.read_inbox(store, user.id, cid)


@router.post("/notifications/read", response_model=NotificationInbox, responses=ERRORS,
             summary="Mark specified incident notifications read for the signed-in account")
def mark_notifications_read(
    body: NotificationReadRequest,
    store: SqlStore = Depends(get_store),
    user: User = Depends(get_current_user),
    cid: str = Depends(correlation_id),
):
    notifications.mark_read(store, user.id, body.incident_ids)
    return notifications.read_inbox(store, user.id, cid)


@router.get("/statistics/overview", response_model=AnalyticsOverview, responses=ERRORS,
            summary="Read-only incident cohort statistics (UTC calendar periods)")
def statistics_overview(
    period: AnalyticsPeriod = "30d",
    store: SqlStore = Depends(get_store),
    user: User = Depends(get_current_user),
    cid: str = Depends(correlation_id),
):
    return analytics.read_overview(store, period, cid)


@router.get("/incidents/{incident_id}", response_model=Incident, responses=ERRORS,
            summary="Incident details and current status")
def get_incident(incident_id: IdParam, store: SqlStore = Depends(get_store),
                 user: User = Depends(get_current_user)):
    return store.get_incident(incident_id)


@router.get("/incidents/{incident_id}/report", response_class=Response,
            responses={**ERRORS, 200: {"description": "Incident report PDF", "content": {
                "application/pdf": {"schema": {"type": "string", "format": "binary"}}}}},
            summary="Download the current investigation report as PDF")
def download_incident_report(incident_id: IdParam, store: SqlStore = Depends(get_store),
                             user: User = Depends(get_current_user)):
    require_roles(user, {"analyst", "admin"})
    content = incident_report.generate_report(store, incident_id, user.id)
    return Response(content=content, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{incident_report.filename(incident_id)}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/incidents/{incident_id}/investigations", status_code=202, response_model=JobAccepted,
             responses=ERRORS, summary="Start an investigation in the background (idempotent): answers 202 queued, follow it by events or polling")
def start_investigation(
    incident_id: IdParam,
    body: InvestigationStart = InvestigationStart(),
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=200),
    jobs: InvestigationService = Depends(get_jobs),
    user: User = Depends(get_current_user),
    cid: str = Depends(correlation_id),
):
    require_roles(user, {"analyst", "admin"})
    job = jobs.start(incident_id, idempotency_key, body.mode, body.model_id, user.id, cid)
    return JobAccepted(correlation_id=job.correlation_id, job_id=job.job_id,
                       incident_id=job.incident_id, status=job.status)


@router.get("/investigations/{job_id}", response_model=InvestigationJob, responses=ERRORS,
            summary="Investigation status and result (polling and recovery)")
def get_investigation(job_id: IdParam, store: SqlStore = Depends(get_store),
                      user: User = Depends(get_current_user)):
    return store.get_job(job_id)


@router.post("/investigations/{job_id}/review", response_model=InvestigationJob, responses=ERRORS,
             summary="Analyst clears a needs_review investigation so its proposed actions become approvable")
def review_investigation(
    job_id: IdParam,
    body: InvestigationReview,
    store: SqlStore = Depends(get_store),
    user: User = Depends(get_current_user),
):
    require_roles(user, {"analyst", "admin"})
    return store.review_investigation(job_id, user.id, body.correlation_id, body.note)


@router.get("/incidents/{incident_id}/evidence", response_model=EvidenceList, responses=ERRORS,
            summary="Retrieved evidence and provenance")
def get_evidence(incident_id: IdParam, store: SqlStore = Depends(get_store),
                 user: User = Depends(get_current_user), cid: str = Depends(correlation_id)):
    store.get_incident(incident_id)  # 404 when the incident does not exist
    return EvidenceList(correlation_id=cid, incident_id=incident_id, evidence=store.list_evidence(incident_id))


@router.get("/incidents/{incident_id}/graph", response_model=IncidentGraph, responses=ERRORS,
            summary="Incident knowledge-graph view (nodes/edges), best-effort")
async def get_incident_graph_route(incident_id: IdParam, store: SqlStore = Depends(get_store),
                                    user: User = Depends(get_current_user), cid: str = Depends(correlation_id)):
    store.get_incident(incident_id)  # 404 when the incident does not exist
    try:
        # Lazy import: knowledge_graph.incident_view pulls in the neo4j driver (and, through
        # rag.vector, qdrant_client) -- real but heavy dependencies that most of the backend, and
        # most local dev work, does not need. Importing here instead of at module load time keeps
        # the rest of the API working with only backend/requirements.txt installed; this one route
        # degrades to available=False instead of the whole app failing to start.
        from ..graph_integration import read_backend_incident_graph
        from neo4j.exceptions import GqlError
    except ImportError:
        logger.info("graph backend not installed; GET .../graph returning available=False for %s", incident_id)
        return IncidentGraph(correlation_id=cid, incident_id=incident_id, available=False)
    try:
        # get_incident_graph is synchronous (a blocking Neo4j driver call): run it off the event
        # loop so one slow or unreachable graph query cannot stall every other request.
        result = await run_in_threadpool(read_backend_incident_graph, store, incident_id, cid)
    except (ImportError, ValueError, RuntimeError, PermissionError, GqlError) as exc:
        # Expected, not a bug: the graph backend may not be configured, not initialized, or
        # unreachable (see knowledge_graph/incident_view.py and docs/Aya_student3_handoff.md --
        # today it only has data for the synthetic demo/test namespaces). Evidence (above) remains
        # available regardless, so this degrades the graph view only, not the whole incident page.
        logger.warning("graph backend unavailable for incident %s: %s", incident_id, exc)
        return IncidentGraph(correlation_id=cid, incident_id=incident_id, available=False)
    return IncidentGraph(
        correlation_id=cid, incident_id=incident_id, available=True,
        nodes=result.result.nodes, edges=result.result.edges, truncated=result.result.truncated,
    )


def _evaluation_result_kind(path: pathlib.Path) -> str:
    return EVALUATION_RESULT_KIND.get(path.suffix.lstrip("."), "other")


@router.get("/evaluation/results", response_model=EvaluationResultsList, responses=ERRORS,
            summary="Experiment-summary source files (evaluation/results/), most recent first")
async def list_evaluation_results(user: User = Depends(get_current_user), cid: str = Depends(correlation_id)):
    entries: list[EvaluationResultFile] = []
    if EVALUATION_RESULTS_DIR.is_dir():
        for path in EVALUATION_RESULTS_DIR.iterdir():
            if not path.is_file():
                continue
            stat = path.stat()
            entries.append(EvaluationResultFile(
                name=path.name, kind=_evaluation_result_kind(path), size_bytes=stat.st_size,
                modified_at=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
            ))
    entries.sort(key=lambda entry: entry.modified_at, reverse=True)
    return EvaluationResultsList(correlation_id=cid, results=entries)


@router.get("/evaluation/results/{name}", response_model=EvaluationResultContent, responses=ERRORS,
            summary="Raw content of one experiment-summary source file")
async def get_evaluation_result(
    name: Annotated[str, Path(min_length=1, max_length=200)],
    user: User = Depends(get_current_user), cid: str = Depends(correlation_id),
):
    # name must be a bare filename -- no path separators, no "..". pathlib.Path(name).name strips
    # any directory components, so comparing it back to the original value rejects anything that
    # would otherwise try to escape EVALUATION_RESULTS_DIR.
    if not name or pathlib.Path(name).name != name or name in (".", ".."):
        raise ApiError(404, ErrorCode.NOT_FOUND, "Result file not found")
    path = EVALUATION_RESULTS_DIR / name
    if not path.is_file():
        raise ApiError(404, ErrorCode.NOT_FOUND, "Result file not found")
    if path.stat().st_size > EVALUATION_RESULT_MAX_BYTES:
        raise ApiError(422, ErrorCode.VALIDATION_ERROR, "Result file is too large to preview here")
    text = path.read_text(encoding="utf-8", errors="replace")
    return EvaluationResultContent(correlation_id=cid, name=name, kind=_evaluation_result_kind(path), text=text)


@router.post("/actions/{action_id}/decisions", response_model=ActionDecision,
             responses={**ERRORS, 200: {"model": ActionDecision}, 202: {"model": ActionDecision}},
             summary="Approve or reject the exact proposal that was shown")
def decide_action(
    decision: ActionDecision,
    response: Response,
    action_id: IdParam,
    store: SqlStore = Depends(get_store),
    user: User = Depends(get_current_user),
    executions: ExecutionService = Depends(get_executions),
):
    stored = gate.decide(store, action_id, decision, user, decision.correlation_id)
    if stored.decision == DecisionType.approved:
        # The gate only decides; it never executes. Starting the sandbox run is a separate step,
        # the same way starting an investigation is separate from accepting the alert that asked for it.
        executions.start(action_id, decision.correlation_id)
    response.status_code = 202 if stored.decision == DecisionType.approved else 200
    return stored


@router.get("/actions/{action_id}", response_model=ActionView, responses=ERRORS,
            summary="Proposal, decision and execution status")
def get_action(action_id: IdParam, store: SqlStore = Depends(get_store),
               user: User = Depends(get_current_user), cid: str = Depends(correlation_id)):
    proposal, decision, execution = store.get_action_view(action_id)
    return ActionView(correlation_id=cid, proposal=proposal, decision=decision, execution=execution)


@router.get("/health", response_model=HealthResponse, responses=ERRORS, summary="Liveness and readiness")
def health(request: Request, store: SqlStore = Depends(get_store), cid: str = Depends(correlation_id)):
    database_ok = store.ping()
    return HealthResponse(correlation_id=cid, status="ok" if database_ok else "degraded",
                          version=request.app.version,
                          checks={"database": "ok" if database_ok else "unreachable"})


@router.get("/incidents/{incident_id}/events", response_model=EventPage, responses=ERRORS,
            summary="Live events of an incident, from the database (to catch up after a gap)")
def list_events(
    incident_id: IdParam,
    after_sequence: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    store: SqlStore = Depends(get_store),
    user: User = Depends(get_current_user),
    cid: str = Depends(correlation_id),
):
    store.get_incident(incident_id)  # 404 when the incident does not exist
    items = store.list_events(incident_id, after_sequence, limit)
    return EventPage(correlation_id=cid, incident_id=incident_id, items=items,
                     last_sequence=items[-1].sequence if items else after_sequence)


@router.post("/ws/tickets", response_model=WsTicket, status_code=201, responses=ERRORS,
             summary="One-use ticket to open the WebSocket (never put long-lived tokens in a URL)")
def create_ws_ticket(
    response: Response,
    store: SqlStore = Depends(get_store),
    user: User = Depends(get_current_user),
    cid: str = Depends(correlation_id),
):
    ticket, ttl = store.create_ws_ticket(user.id, user.role)
    response.headers["Cache-Control"] = "no-store"
    return WsTicket(correlation_id=cid, ticket=ticket, expires_in_seconds=ttl)


@router.get("/incidents/{incident_id}/actions", response_model=ActionList, responses=ERRORS,
            summary="All action proposals of an incident, with decisions and execution status")
def list_incident_actions(incident_id: IdParam, store: SqlStore = Depends(get_store),
                          user: User = Depends(get_current_user), cid: str = Depends(correlation_id)):
    store.get_incident(incident_id)  # 404 when the incident does not exist
    items = [ActionView(correlation_id=cid, proposal=proposal, decision=decision, execution=execution)
             for proposal, decision, execution in store.list_action_views(incident_id)]
    return ActionList(correlation_id=cid, incident_id=incident_id, items=items)
