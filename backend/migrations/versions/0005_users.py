"""users: real accounts for authentication (Step 8)

Revision ID: 0005
Revises: 0004

Replaces the DEV_USER stub in backend/auth.py with real identity: a users table
(user_id, username, password_hash, role, is_active, created_at) plus three seeded dev/demo
accounts so every environment that runs migrations (not just "seed_demo" demo mode) has
somewhere to log in from a clean database:

  * analyst-01 / analyst  (role: analyst)
  * admin-01   / admin    (role: admin)
  * viewer-01  / viewer   (role: viewer)

These usernames match the ids the dev stub and the demo data already used, so the seeded
demo incident's existing approved_by/actor fields ("analyst-01" etc.) still line up with a
real account once login is in place.

Password hashing: bcrypt, with a per-account dev-only password (NOT reused anywhere real --
see student4_progress.md). A fixed password is hashed with bcrypt's own random salt, so the
three stored hashes differ even though this migration's source is public.
"""
from datetime import datetime, timezone
from typing import Sequence, Union

import bcrypt
from alembic import op
import sqlalchemy as sa

revision: str = '0005'
down_revision: Union[str, None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TIMESTAMP = sa.DateTime(timezone=True)

USERS_TABLE = sa.table(
    'users',
    sa.column('user_id', sa.String),
    sa.column('username', sa.String),
    sa.column('password_hash', sa.String),
    sa.column('role', sa.String),
    sa.column('is_active', sa.Boolean),
    sa.column('created_at', TIMESTAMP),
)

# Dev/demo-only accounts and passwords. Never used for anything real; rotate jwt_secret and
# these passwords (or disable the accounts) before any non-local deployment.
DEV_ACCOUNTS = [
    ("analyst-01", "analyst-01", "analyst-dev-pass", "analyst"),
    ("admin-01", "admin-01", "admin-dev-pass", "admin"),
    ("viewer-01", "viewer-01", "viewer-dev-pass", "viewer"),
]


def _hash(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def upgrade() -> None:
    op.create_table(
        'users',
        sa.Column('user_id', sa.String(length=200), nullable=False),
        sa.Column('username', sa.String(length=100), nullable=False),
        sa.Column('password_hash', sa.String(length=100), nullable=False),
        sa.Column('role', sa.String(length=16), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('created_at', TIMESTAMP, nullable=False),
        sa.PrimaryKeyConstraint('user_id', name=op.f('pk_users')),
        sa.UniqueConstraint('username', name=op.f('uq_users_username')),
    )

    now = datetime.now(timezone.utc)
    op.bulk_insert(USERS_TABLE, [
        {
            "user_id": user_id, "username": username, "password_hash": _hash(password),
            "role": role, "is_active": True, "created_at": now,
        }
        for user_id, username, password, role in DEV_ACCOUNTS
    ])


def downgrade() -> None:
    op.drop_table('users')
