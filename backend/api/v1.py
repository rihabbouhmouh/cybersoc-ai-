"""REST API v1 (agreement section 5). Prefix: /api/v1."""
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response

from contracts.models import (
    ActionDecision,
    AlertEvent,
    DecisionType,
    ErrorResponse,
    Incident,
    IncidentStatus,
    Severity,
)

from .. import gate
from ..auth import User, get_current_user, require_roles
from ..errors import ApiError
from ..store import InMemoryStore
from .models import (
    ActionView,
    AlertAccepted,
    EvidenceList,
    HealthResponse,
    IncidentPage,
    InvestigationJob,
    InvestigationStart,
    JobAccepted,
)

router = APIRouter(prefix="/api/v1")

ERRORS = {code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 429, 500)}
IdParam = Annotated[str, Path(min_length=1, max_length=200)]


def get_store(request: Request) -> InMemoryStore:
    return request.app.state.store


def correlation_id(request: Request) -> str:
    return request.state.correlation_id


@router.post("/alerts", status_code=202, response_model=AlertAccepted, responses=ERRORS,
             summary="Ingest a validated alert")
def ingest_alert(event: AlertEvent, store: InMemoryStore = Depends(get_store)):
    # TODO Step 8: authenticate the sender (Wazuh webhook secret or service token).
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
    store: InMemoryStore = Depends(get_store),
    cid: str = Depends(correlation_id),
):
    offset = int(cursor) if cursor else 0
    items, next_cursor = store.list_incidents(status, severity, offset, limit)
    return IncidentPage(correlation_id=cid, items=items, next_cursor=next_cursor)


@router.get("/incidents/{incident_id}", response_model=Incident, responses=ERRORS,
            summary="Incident details and current status")
def get_incident(incident_id: IdParam, store: InMemoryStore = Depends(get_store)):
    return store.get_incident(incident_id)


@router.post("/incidents/{incident_id}/investigations", status_code=202, response_model=JobAccepted,
             responses=ERRORS, summary="Start an investigation (idempotent)")
def start_investigation(
    incident_id: IdParam,
    body: InvestigationStart = InvestigationStart(),
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=200),
    store: InMemoryStore = Depends(get_store),
    user: User = Depends(get_current_user),
    cid: str = Depends(correlation_id),
):
    require_roles(user, {"analyst", "admin"})
    job = store.start_investigation(incident_id, idempotency_key, body.mode, body.model_id, user.id, cid)
    return JobAccepted(correlation_id=job.correlation_id, job_id=job.job_id,
                       incident_id=job.incident_id, status=job.status)


@router.get("/investigations/{job_id}", response_model=InvestigationJob, responses=ERRORS,
            summary="Investigation status and result (polling and recovery)")
def get_investigation(job_id: IdParam, store: InMemoryStore = Depends(get_store)):
    return store.get_job(job_id)


@router.get("/incidents/{incident_id}/evidence", response_model=EvidenceList, responses=ERRORS,
            summary="Retrieved evidence and provenance")
def get_evidence(incident_id: IdParam, store: InMemoryStore = Depends(get_store),
                 cid: str = Depends(correlation_id)):
    store.get_incident(incident_id)
    return EvidenceList(correlation_id=cid, incident_id=incident_id,
                        evidence=store.evidence.get(incident_id, []))


@router.post("/actions/{action_id}/decisions", response_model=ActionDecision,
             responses={**ERRORS, 200: {"model": ActionDecision}, 202: {"model": ActionDecision}},
             summary="Approve or reject the exact proposal that was shown")
def decide_action(
    decision: ActionDecision,
    response: Response,
    action_id: IdParam,
    store: InMemoryStore = Depends(get_store),
    user: User = Depends(get_current_user),
):
    stored = gate.decide(store, action_id, decision, user, decision.correlation_id)
    response.status_code = 202 if stored.decision == DecisionType.approved else 200
    return stored


@router.get("/actions/{action_id}", response_model=ActionView, responses=ERRORS,
            summary="Proposal, decision and execution status")
def get_action(action_id: IdParam, store: InMemoryStore = Depends(get_store),
               cid: str = Depends(correlation_id)):
    proposal = store.proposals.get(action_id)
    if proposal is None:
        raise ApiError(404, gate.ErrorCode.NOT_FOUND, "Action not found")
    return ActionView(correlation_id=cid, proposal=proposal,
                      decision=store.decisions.get(action_id), execution=store.executions.get(action_id))


@router.get("/health", response_model=HealthResponse, responses=ERRORS, summary="Liveness and readiness")
def health(request: Request, cid: str = Depends(correlation_id)):
    return HealthResponse(correlation_id=cid, status="ok", version=request.app.version,
                          checks={"store": "in_memory", "database": "not_configured"})
