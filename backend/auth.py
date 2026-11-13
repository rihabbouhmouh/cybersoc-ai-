"""Authentication placeholder.

DEV STUB: every request is treated as analyst-01. Step 8 replaces get_current_user with
JWT login. The role checks below already run, so the rest of the code does not change.
"""
from dataclasses import dataclass
from typing import Literal

from contracts.models import ErrorCode

from .errors import ApiError

Role = Literal["viewer", "analyst", "admin"]  # PROPOSAL: viewer is read-only


@dataclass(frozen=True)
class User:
    id: str
    role: Role


DEV_USER = User(id="analyst-01", role="analyst")


def get_current_user() -> User:
    return DEV_USER


def require_roles(user: User, allowed: set[str]) -> None:
    if user.role not in allowed:
        raise ApiError(403, ErrorCode.FORBIDDEN, "Your role is not allowed to do this")
