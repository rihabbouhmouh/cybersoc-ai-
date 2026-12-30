"""WebSocket for live events (agreement section 7.1):  WSS /api/v1/ws/incidents?token=<ticket>

Flow
  1. The page asks  POST /api/v1/ws/tickets  (normal authentication) and gets a one-use ticket.
  2. It connects with ?token=<ticket>. The ticket is consumed at once and cannot be reused.
  3. It sends {"action": "subscribe", "incident_id": "...", "last_sequence": N}. The server
     answers {"kind": "subscribed"} (or {"kind": "error", ...}), replays the events after N, then
     keeps sending new ones. {"action": "unsubscribe", ...} stops them.
Events are notifications, not the source of truth: after a gap, call the REST routes to reconcile.

Close codes: 1008 origin not allowed, 4401 missing/invalid/used/expired ticket, 1003 not text,
1009 message too large, 1011 server problem.
The server looks for new events in the database every ws_poll_seconds, so it also works with
several server processes and needs no extra message broker.
"""
import asyncio
import logging
from typing import Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Query, WebSocket
from pydantic import ValidationError

from contracts.events import WsClientMessage, WsControl
from contracts.models import ErrorCode

from ..errors import ApiError

logger = logging.getLogger("soc.ws")
router = APIRouter(prefix="/api/v1")

MAX_SUBSCRIPTIONS = 20
MAX_MESSAGE_CHARS = 2000
BATCH = 200


def origin_allowed(websocket: WebSocket, allowed: list[str]) -> bool:
    """Browsers always send Origin on WebSockets. A page from another site must not be able to open
    one with the visitor's session (cross-site WebSocket hijacking). Scripts send no Origin and
    are still protected by the ticket."""
    origin = websocket.headers.get("origin")
    if origin is None:
        return True
    if origin.rstrip("/") in allowed:
        return True
    host = websocket.headers.get("host")
    return host is not None and urlsplit(origin).netloc == host


async def _control(websocket: WebSocket, kind: str, incident_id: Optional[str] = None,
                   code: Optional[ErrorCode] = None, message: Optional[str] = None) -> None:
    await websocket.send_text(WsControl(kind=kind, incident_id=incident_id, code=code,
                                        message=message).model_dump_json(exclude_none=True))


@router.websocket("/ws/incidents")
async def incident_events(websocket: WebSocket, token: str = Query("", max_length=200)):
    store = websocket.app.state.store
    settings = websocket.app.state.settings

    if not origin_allowed(websocket, settings.allowed_origin_list):
        await websocket.close(code=1008)
        return
    identity = await asyncio.to_thread(store.consume_ws_ticket, token)
    await websocket.accept()
    if identity is None:
        await websocket.close(code=4401)  # accepted first, so the page can tell "get a new ticket" from "network down"
        return

    inbox: asyncio.Queue = asyncio.Queue()

    async def reader() -> None:
        try:
            while True:
                message = await websocket.receive()
                await inbox.put(message)
                if message["type"] == "websocket.disconnect":
                    return
        except Exception:  # noqa: BLE001 - any failure of the socket ends the connection
            await inbox.put({"type": "websocket.disconnect"})

    reader_task = asyncio.create_task(reader())
    subscriptions: dict[str, int] = {}  # incident_id -> last sequence already sent

    async def handle(text: str) -> None:
        try:
            message = WsClientMessage.model_validate_json(text)
        except ValidationError:
            await _control(websocket, "error", code=ErrorCode.VALIDATION_ERROR, message="Invalid message")
            return
        if message.action == "unsubscribe":
            subscriptions.pop(message.incident_id, None)
            await _control(websocket, "unsubscribed", message.incident_id)
            return
        if message.incident_id not in subscriptions and len(subscriptions) >= MAX_SUBSCRIPTIONS:
            await _control(websocket, "error", message.incident_id, ErrorCode.RATE_LIMITED, "Too many subscriptions")
            return
        try:  # authorization: any signed-in role may follow an incident that exists
            await asyncio.to_thread(store.get_incident, message.incident_id)
        except ApiError:
            await _control(websocket, "error", message.incident_id, ErrorCode.NOT_FOUND, "Incident not found")
            return
        subscriptions[message.incident_id] = message.last_sequence
        await _control(websocket, "subscribed", message.incident_id)

    async def push_new_events() -> None:
        for incident_id in list(subscriptions):
            while incident_id in subscriptions:
                events = await asyncio.to_thread(store.list_events, incident_id, subscriptions[incident_id], BATCH)
                for event in events:
                    await websocket.send_text(event.model_dump_json())
                    subscriptions[incident_id] = event.sequence
                if len(events) < BATCH:
                    break

    try:
        while True:
            try:
                message = await asyncio.wait_for(inbox.get(), timeout=settings.ws_poll_seconds)
            except asyncio.TimeoutError:
                message = None
            if message is not None:
                if message["type"] == "websocket.disconnect":
                    break
                text = message.get("text")
                if text is None:
                    await websocket.close(code=1003)
                    break
                if len(text) > MAX_MESSAGE_CHARS:
                    await websocket.close(code=1009)
                    break
                await handle(text)
            await push_new_events()
    except Exception:  # noqa: BLE001
        logger.exception("websocket closed after an error")
        try:
            await websocket.close(code=1011)
        except Exception:  # noqa: BLE001 - already closed
            pass
    finally:
        reader_task.cancel()
