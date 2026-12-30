"""live events and websocket tickets

Revision ID: 0002
Revises: 0001

Adds the persisted live-event log (append-only, per-incident sequence) and one-use WebSocket tickets.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0002'
down_revision: Union[str, None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Static copies of the column types: a migration must not change when application code changes.
TIMESTAMP = sa.DateTime(timezone=True)
JSON_DOC = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table('ws_tickets',
    sa.Column('ticket_hash', sa.String(length=64), nullable=False),
    sa.Column('user_id', sa.String(length=200), nullable=False),
    sa.Column('role', sa.String(length=16), nullable=False),
    sa.Column('expires_at', TIMESTAMP, nullable=False),
    sa.Column('used_at', TIMESTAMP, nullable=True),
    sa.PrimaryKeyConstraint('ticket_hash', name=op.f('pk_ws_tickets'))
    )
    op.create_index(op.f('ix_ws_tickets_expires_at'), 'ws_tickets', ['expires_at'], unique=False)
    op.create_table('incident_events',
    sa.Column('event_id', sa.String(length=200), nullable=False),
    sa.Column('incident_id', sa.String(length=200), nullable=False),
    sa.Column('sequence', sa.Integer(), nullable=False),
    sa.Column('type', sa.String(length=64), nullable=False),
    sa.Column('occurred_at', TIMESTAMP, nullable=False),
    sa.Column('correlation_id', sa.String(length=200), nullable=False),
    sa.Column('payload', JSON_DOC, nullable=False),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.incident_id'], name=op.f('fk_incident_events_incident_id_incidents')),
    sa.PrimaryKeyConstraint('event_id', name=op.f('pk_incident_events')),
    sa.UniqueConstraint('incident_id', 'sequence', name=op.f('uq_incident_events_incident_id_sequence'))
    )
    op.create_index(op.f('ix_incident_events_incident_id'), 'incident_events', ['incident_id'], unique=False)
    _protect_event_log()


def downgrade() -> None:
    op.drop_index(op.f('ix_incident_events_incident_id'), table_name='incident_events')
    op.drop_table('incident_events')
    op.drop_index(op.f('ix_ws_tickets_expires_at'), table_name='ws_tickets')
    op.drop_table('ws_tickets')


APPEND_ONLY_MESSAGE = "this table is append-only: rows cannot be changed or deleted"


def _protect_event_log() -> None:
    """The event log can only grow. (Dropping the table in a downgrade removes its triggers.)"""
    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        # soc_refuse_change() was created by migration 0001
        op.execute(
            "CREATE TRIGGER incident_events_append_only BEFORE UPDATE OR DELETE ON incident_events "
            "FOR EACH ROW EXECUTE FUNCTION soc_refuse_change()"
        )
        op.execute(
            "CREATE TRIGGER incident_events_no_truncate BEFORE TRUNCATE ON incident_events "
            "FOR EACH STATEMENT EXECUTE FUNCTION soc_refuse_change()"
        )
    elif dialect == "sqlite":
        for event in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER incident_events_no_{event.lower()} BEFORE {event} ON incident_events "
                f"BEGIN SELECT RAISE(ABORT, '{APPEND_ONLY_MESSAGE}'); END"
            )
    else:
        raise NotImplementedError(f"no event-log protection defined for {dialect}")
