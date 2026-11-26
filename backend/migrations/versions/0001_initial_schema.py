"""initial schema

Revision ID: 0001
Revises:

Tables for alerts, incidents, investigations, evidence, action proposals, decisions,
executions and the audit log, plus database-level safety rules (triggers) that hold even
if application code has a bug:
  * audit_events and action_decisions are append-only
  * action proposals can never be deleted, and the fields covered by the approval hash
    (action, incident, type, parameters, expiry, hash) cannot be changed
  * a decision must carry the hash of the stored proposal (composite foreign key),
    and there is at most one decision per action (unique)
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0001'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Static copies of the column types: a migration must not change when application code changes.
TIMESTAMP = sa.DateTime(timezone=True)
JSON_DOC = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table('audit_events',
    sa.Column('seq', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('audit_event_id', sa.String(length=200), nullable=False),
    sa.Column('event_type', sa.String(length=64), nullable=False),
    sa.Column('actor', sa.String(length=200), nullable=False),
    sa.Column('subject_id', sa.String(length=200), nullable=False),
    sa.Column('outcome', sa.String(length=16), nullable=False),
    sa.Column('correlation_id', sa.String(length=200), nullable=False),
    sa.Column('at', TIMESTAMP, nullable=False),
    sa.Column('details', JSON_DOC, nullable=False),
    sa.PrimaryKeyConstraint('seq', name=op.f('pk_audit_events')),
    sa.UniqueConstraint('audit_event_id', name=op.f('uq_audit_events_audit_event_id'))
    )
    op.create_index(op.f('ix_audit_events_event_type'), 'audit_events', ['event_type'], unique=False)
    op.create_index(op.f('ix_audit_events_subject_id'), 'audit_events', ['subject_id'], unique=False)
    op.create_table('incidents',
    sa.Column('incident_id', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('severity', sa.String(length=32), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('created_at', TIMESTAMP, nullable=False),
    sa.Column('updated_at', TIMESTAMP, nullable=False),
    sa.Column('current_investigation_id', sa.String(length=200), nullable=True),
    sa.Column('payload', JSON_DOC, nullable=False),
    sa.PrimaryKeyConstraint('incident_id', name=op.f('pk_incidents'))
    )
    op.create_index(op.f('ix_incidents_created_at'), 'incidents', ['created_at'], unique=False)
    op.create_index(op.f('ix_incidents_severity'), 'incidents', ['severity'], unique=False)
    op.create_index(op.f('ix_incidents_status'), 'incidents', ['status'], unique=False)
    op.create_table('action_proposals',
    sa.Column('action_id', sa.String(length=200), nullable=False),
    sa.Column('incident_id', sa.String(length=200), nullable=False),
    sa.Column('action_type', sa.String(length=64), nullable=False),
    sa.Column('parameters', JSON_DOC, nullable=False),
    sa.Column('expires_at', TIMESTAMP, nullable=False),
    sa.Column('proposal_hash', sa.String(length=71), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('payload', JSON_DOC, nullable=False),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.incident_id'], name=op.f('fk_action_proposals_incident_id_incidents')),
    sa.PrimaryKeyConstraint('action_id', name=op.f('pk_action_proposals')),
    sa.UniqueConstraint('action_id', 'proposal_hash', name=op.f('uq_action_proposals_action_id_proposal_hash'))
    )
    op.create_index(op.f('ix_action_proposals_incident_id'), 'action_proposals', ['incident_id'], unique=False)
    op.create_index(op.f('ix_action_proposals_status'), 'action_proposals', ['status'], unique=False)
    op.create_table('alerts',
    sa.Column('alert_id', sa.String(length=200), nullable=False),
    sa.Column('event_id', sa.String(length=200), nullable=False),
    sa.Column('source', sa.String(length=32), nullable=False),
    sa.Column('external_id', sa.String(length=200), nullable=False),
    sa.Column('incident_id', sa.String(length=200), nullable=False),
    sa.Column('received_at', TIMESTAMP, nullable=False),
    sa.Column('payload', JSON_DOC, nullable=False),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.incident_id'], name=op.f('fk_alerts_incident_id_incidents')),
    sa.PrimaryKeyConstraint('alert_id', name=op.f('pk_alerts')),
    sa.UniqueConstraint('event_id', name=op.f('uq_alerts_event_id')),
    sa.UniqueConstraint('source', 'external_id', name=op.f('uq_alerts_source_external_id'))
    )
    op.create_index(op.f('ix_alerts_incident_id'), 'alerts', ['incident_id'], unique=False)
    op.create_table('evidence',
    sa.Column('row_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('evidence_id', sa.String(length=200), nullable=False),
    sa.Column('incident_id', sa.String(length=200), nullable=False),
    sa.Column('retrieved_at', TIMESTAMP, nullable=False),
    sa.Column('payload', JSON_DOC, nullable=False),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.incident_id'], name=op.f('fk_evidence_incident_id_incidents')),
    sa.PrimaryKeyConstraint('row_id', name=op.f('pk_evidence')),
    sa.UniqueConstraint('evidence_id', name=op.f('uq_evidence_evidence_id'))
    )
    op.create_index(op.f('ix_evidence_incident_id'), 'evidence', ['incident_id'], unique=False)
    op.create_table('investigation_jobs',
    sa.Column('job_id', sa.String(length=200), nullable=False),
    sa.Column('incident_id', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('created_at', TIMESTAMP, nullable=False),
    sa.Column('payload', JSON_DOC, nullable=False),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.incident_id'], name=op.f('fk_investigation_jobs_incident_id_incidents')),
    sa.PrimaryKeyConstraint('job_id', name=op.f('pk_investigation_jobs'))
    )
    op.create_index(op.f('ix_investigation_jobs_incident_id'), 'investigation_jobs', ['incident_id'], unique=False)
    op.create_table('action_decisions',
    sa.Column('decision_id', sa.String(length=200), nullable=False),
    sa.Column('action_id', sa.String(length=200), nullable=False),
    sa.Column('proposal_hash', sa.String(length=71), nullable=False),
    sa.Column('decision', sa.String(length=16), nullable=False),
    sa.Column('approved_by', sa.String(length=200), nullable=False),
    sa.Column('decided_at', TIMESTAMP, nullable=False),
    sa.Column('received_payload', JSON_DOC, nullable=False),
    sa.Column('stored_payload', JSON_DOC, nullable=False),
    sa.ForeignKeyConstraint(['action_id', 'proposal_hash'], ['action_proposals.action_id', 'action_proposals.proposal_hash'], name=op.f('fk_action_decisions_action_id_proposal_hash_action_proposals')),
    sa.PrimaryKeyConstraint('decision_id', name=op.f('pk_action_decisions')),
    sa.UniqueConstraint('action_id', name=op.f('uq_action_decisions_action_id'))
    )
    op.create_table('action_executions',
    sa.Column('execution_id', sa.String(length=200), nullable=False),
    sa.Column('action_id', sa.String(length=200), nullable=False),
    sa.Column('status', sa.String(length=32), nullable=False),
    sa.Column('started_at', TIMESTAMP, nullable=False),
    sa.Column('payload', JSON_DOC, nullable=False),
    sa.ForeignKeyConstraint(['action_id'], ['action_proposals.action_id'], name=op.f('fk_action_executions_action_id_action_proposals')),
    sa.PrimaryKeyConstraint('execution_id', name=op.f('pk_action_executions')),
    sa.UniqueConstraint('action_id', name=op.f('uq_action_executions_action_id'))
    )
    op.create_table('idempotency_keys',
    sa.Column('incident_id', sa.String(length=200), nullable=False),
    sa.Column('key', sa.String(length=200), nullable=False),
    sa.Column('job_id', sa.String(length=200), nullable=False),
    sa.Column('created_at', TIMESTAMP, nullable=False),
    sa.ForeignKeyConstraint(['incident_id'], ['incidents.incident_id'], name=op.f('fk_idempotency_keys_incident_id_incidents')),
    sa.ForeignKeyConstraint(['job_id'], ['investigation_jobs.job_id'], name=op.f('fk_idempotency_keys_job_id_investigation_jobs')),
    sa.PrimaryKeyConstraint('incident_id', 'key', name=op.f('pk_idempotency_keys'))
    )
    _create_safety_triggers()


def downgrade() -> None:
    op.drop_table('idempotency_keys')
    op.drop_table('action_executions')
    op.drop_table('action_decisions')
    op.drop_index(op.f('ix_investigation_jobs_incident_id'), table_name='investigation_jobs')
    op.drop_table('investigation_jobs')
    op.drop_index(op.f('ix_evidence_incident_id'), table_name='evidence')
    op.drop_table('evidence')
    op.drop_index(op.f('ix_alerts_incident_id'), table_name='alerts')
    op.drop_table('alerts')
    op.drop_index(op.f('ix_action_proposals_status'), table_name='action_proposals')
    op.drop_index(op.f('ix_action_proposals_incident_id'), table_name='action_proposals')
    op.drop_table('action_proposals')
    op.drop_index(op.f('ix_incidents_status'), table_name='incidents')
    op.drop_index(op.f('ix_incidents_severity'), table_name='incidents')
    op.drop_index(op.f('ix_incidents_created_at'), table_name='incidents')
    op.drop_table('incidents')
    op.drop_index(op.f('ix_audit_events_subject_id'), table_name='audit_events')
    op.drop_index(op.f('ix_audit_events_event_type'), table_name='audit_events')
    op.drop_table('audit_events')
    _drop_safety_functions()


# --------------------------------------------------------------------------- #
# Safety rules enforced by the database itself
# --------------------------------------------------------------------------- #
PROPOSAL_MESSAGE = "action proposal fields covered by the approval hash cannot be changed"
APPEND_ONLY_MESSAGE = "this table is append-only: rows cannot be changed or deleted"
IMMUTABLE_PROPOSAL_COLUMNS = ["action_id", "incident_id", "action_type", "parameters", "expires_at", "proposal_hash"]
APPEND_ONLY_TABLES = ["audit_events", "action_decisions"]


def _create_safety_triggers() -> None:
    dialect = op.get_bind().dialect.name
    if dialect == "postgresql":
        _postgresql_triggers()
    elif dialect == "sqlite":
        _sqlite_triggers()
    else:
        raise NotImplementedError(f"no safety triggers defined for {dialect}")


def _postgresql_triggers() -> None:
    op.execute(
        f"""
        CREATE FUNCTION soc_refuse_change() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION '{APPEND_ONLY_MESSAGE}' USING ERRCODE = '55000';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for table in APPEND_ONLY_TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION soc_refuse_change()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION soc_refuse_change()"
        )
    changed = " OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in IMMUTABLE_PROPOSAL_COLUMNS)
    op.execute(
        f"""
        CREATE FUNCTION soc_protect_proposal() RETURNS trigger AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'action proposals cannot be deleted' USING ERRCODE = '55000';
            END IF;
            IF {changed} THEN
                RAISE EXCEPTION '{PROPOSAL_MESSAGE}' USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER action_proposals_protected BEFORE UPDATE OR DELETE ON action_proposals "
        "FOR EACH ROW EXECUTE FUNCTION soc_protect_proposal()"
    )


def _sqlite_triggers() -> None:
    for table in APPEND_ONLY_TABLES:
        for event in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{event.lower()} BEFORE {event} ON {table} "
                f"BEGIN SELECT RAISE(ABORT, '{APPEND_ONLY_MESSAGE}'); END"
            )
    changed = " OR ".join(f"NEW.{c} IS NOT OLD.{c}" for c in IMMUTABLE_PROPOSAL_COLUMNS)
    op.execute(
        f"CREATE TRIGGER action_proposals_immutable BEFORE UPDATE ON action_proposals WHEN {changed} "
        f"BEGIN SELECT RAISE(ABORT, '{PROPOSAL_MESSAGE}'); END"
    )
    op.execute(
        "CREATE TRIGGER action_proposals_no_delete BEFORE DELETE ON action_proposals "
        "BEGIN SELECT RAISE(ABORT, 'action proposals cannot be deleted'); END"
    )


def _drop_safety_functions() -> None:
    # Dropping a table drops its triggers. PostgreSQL functions must be dropped explicitly.
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP FUNCTION IF EXISTS soc_protect_proposal()")
        op.execute("DROP FUNCTION IF EXISTS soc_refuse_change()")
