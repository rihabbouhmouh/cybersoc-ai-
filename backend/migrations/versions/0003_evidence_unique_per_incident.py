"""evidence ids are unique per incident, not globally

Revision ID: 0003
Revises: 0002

Why: a retriever gives the same evidence id to the same source passage every time (for example the
MITRE technique T1110). With a global unique constraint the second incident that cites it made the whole
investigation fail. Now the same id may exist once for each incident; inside one incident it is still unique.

Existing data is not touched (every id was unique before, so every id is still unique per incident).
Downgrade is refused with an explanation when two incidents hold the same evidence id.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0003'
down_revision: Union[str, None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD = 'uq_evidence_evidence_id'
NEW = 'uq_evidence_incident_id_evidence_id'


def upgrade() -> None:
    # batch mode: SQLite cannot drop a constraint in place, so it rebuilds the table; PostgreSQL just alters it
    with op.batch_alter_table('evidence') as batch:
        batch.drop_constraint(OLD, type_='unique')
        batch.create_unique_constraint(NEW, ['incident_id', 'evidence_id'])


def downgrade() -> None:
    shared = op.get_bind().execute(sa.text(
        "SELECT evidence_id FROM evidence GROUP BY evidence_id HAVING COUNT(*) > 1 LIMIT 1")).first()
    if shared is not None:
        raise RuntimeError(
            "Cannot go back to migration 0002: the same evidence id is stored for more than one incident "
            "(global uniqueness would be violated). Nothing was changed.")
    with op.batch_alter_table('evidence') as batch:
        batch.drop_constraint(NEW, type_='unique')
        batch.create_unique_constraint(OLD, ['evidence_id'])
