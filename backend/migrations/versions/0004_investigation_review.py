"""needs_review: track whether an investigation has been reviewed, and which investigation
proposed each action

Revision ID: 0004
Revises: 0003

Why: agreed with Student 2 and Student 3 (2026-12-07). InvestigationStatus gained needs_review for
a completed analysis with no calibrated confidence source. The Security Gate must refuse to
*approve* (not reject) an action whose investigation is still needs_review and has not been
reviewed by an analyst yet. That needs two additive, nullable columns:

  * investigation_jobs.reviewed_at / reviewed_by -- set once by POST /investigations/{job_id}/review
  * action_proposals.investigation_id -- which job proposed this action, so the gate can look its
    review state up without touching every other row's JSON payload

Existing data is untouched: every column is nullable, so rows written before this migration simply
read back as "not from a tracked investigation" / "not reviewed", which is correct for them (they
all predate needs_review and were never blocked).

SQLite gotcha, handled below: SQLite has no ALTER TABLE ADD COLUMN ... FOREIGN KEY, so Alembic's
batch mode rebuilds the whole action_proposals table (copy to a new table, drop, rename) to add the
investigation_id column. That rebuild does NOT carry over the hand-written immutability triggers
from migration 0001 (action_proposals_immutable, action_proposals_no_delete) -- a SQLite trigger is
attached to a table by name via CREATE TRIGGER, and a freshly-created replacement table starts with
none. So on SQLite only, this migration recreates those two triggers after the rebuild, now also
covering the new investigation_id column (it is not part of the approval hash, but, like the other
six fields, it must never change once a proposal is stored). PostgreSQL's ALTER TABLE ADD COLUMN
never rebuilds the table, so its trigger (action_proposals_protected) is untouched there and needs
no action.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0004'
down_revision: Union[str, None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


TIMESTAMP = sa.DateTime(timezone=True)
PROPOSAL_MESSAGE = "action proposal fields covered by the approval hash cannot be changed"
# Migration 0001's original six hash-covered fields, plus the new investigation_id: not hash-covered,
# but still write-once, so it is folded into the same immutability trigger rather than left exposed.
ORIGINAL_IMMUTABLE_PROPOSAL_COLUMNS = [
    "action_id", "incident_id", "action_type", "parameters", "expires_at", "proposal_hash",
]
IMMUTABLE_PROPOSAL_COLUMNS = ORIGINAL_IMMUTABLE_PROPOSAL_COLUMNS + ["investigation_id"]


def _create_sqlite_proposal_triggers(columns) -> None:
    changed = " OR ".join(f"NEW.{c} IS NOT OLD.{c}" for c in columns)
    op.execute(
        f"CREATE TRIGGER action_proposals_immutable BEFORE UPDATE ON action_proposals WHEN {changed} "
        f"BEGIN SELECT RAISE(ABORT, '{PROPOSAL_MESSAGE}'); END"
    )
    op.execute(
        "CREATE TRIGGER action_proposals_no_delete BEFORE DELETE ON action_proposals "
        "BEGIN SELECT RAISE(ABORT, 'action proposals cannot be deleted'); END"
    )


def upgrade() -> None:
    with op.batch_alter_table('investigation_jobs') as batch:
        batch.add_column(sa.Column('reviewed_at', TIMESTAMP, nullable=True))
        batch.add_column(sa.Column('reviewed_by', sa.String(length=200), nullable=True))
    with op.batch_alter_table('action_proposals') as batch:
        batch.add_column(sa.Column('investigation_id', sa.String(length=200), nullable=True))
        batch.create_foreign_key(
            'fk_action_proposals_investigation_id', 'investigation_jobs',
            ['investigation_id'], ['job_id'])
        batch.create_index('ix_action_proposals_investigation_id', ['investigation_id'])
    if op.get_bind().dialect.name == "sqlite":
        # The batch rebuild above silently dropped migration 0001's triggers; put them back, now
        # also covering investigation_id.
        _create_sqlite_proposal_triggers(IMMUTABLE_PROPOSAL_COLUMNS)


def downgrade() -> None:
    with op.batch_alter_table('action_proposals') as batch:
        batch.drop_index('ix_action_proposals_investigation_id')
        batch.drop_constraint('fk_action_proposals_investigation_id', type_='foreignkey')
        batch.drop_column('investigation_id')
    if op.get_bind().dialect.name == "sqlite":
        # Same story in reverse: this batch rebuild drops the 0004 triggers along with the column,
        # so restore migration 0001's original (six-column, no investigation_id) triggers.
        _create_sqlite_proposal_triggers(ORIGINAL_IMMUTABLE_PROPOSAL_COLUMNS)
    with op.batch_alter_table('investigation_jobs') as batch:
        batch.drop_column('reviewed_by')
        batch.drop_column('reviewed_at')
