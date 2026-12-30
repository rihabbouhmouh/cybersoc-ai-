"""A bounded, database-backed incident inbox; read receipts are per authenticated user."""
from sqlalchemy import and_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from contracts.models import Severity
from .api.models import IncidentNotification, NotificationInbox
from .db import models as m
from .store import SqlStore

INBOX_LIMIT = 30


def read_inbox(store: SqlStore, user_id: str, cid: str) -> NotificationInbox:
    with store.session() as session:
        rows = session.execute(
            select(m.IncidentRow.incident_id, m.IncidentRow.title, m.IncidentRow.severity,
                   m.IncidentRow.created_at, m.NotificationReadRow.read_at)
            .outerjoin(m.NotificationReadRow, and_(
                m.NotificationReadRow.user_id == user_id,
                m.NotificationReadRow.incident_id == m.IncidentRow.incident_id,
            ))
            .order_by(m.IncidentRow.created_at.desc(), m.IncidentRow.incident_id.desc())
            .limit(INBOX_LIMIT)
        ).all()
    items = [
        IncidentNotification(incident_id=row.incident_id, title=row.title,
                             severity=Severity(row.severity), created_at=row.created_at,
                             read=row.read_at is not None)
        for row in rows
    ]
    return NotificationInbox(correlation_id=cid, items=items, unread_count=sum(not item.read for item in items))


def mark_read(store: SqlStore, user_id: str, incident_ids: list[str]) -> None:
    """Only existing incident IDs are acknowledged. Duplicate/retried requests are safe."""
    with store.session() as session:
        existing = session.scalars(select(m.IncidentRow.incident_id).where(
            m.IncidentRow.incident_id.in_(set(incident_ids))
        )).all()
        if not existing:
            return
        insert = pg_insert if store.engine.dialect.name == "postgresql" else sqlite_insert
        stmt = insert(m.NotificationReadRow).values([
            {"user_id": user_id, "incident_id": incident_id, "read_at": store.now()}
            for incident_id in existing
        ]).on_conflict_do_nothing(index_elements=["user_id", "incident_id"])
        session.execute(stmt)
