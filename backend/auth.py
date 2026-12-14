"""Authentication (Step 8): bcrypt-hashed passwords, JWT access tokens.

The token carries only the user id (`sub`); it is NEVER trusted for the role. On every request,
get_current_user() re-reads the user's current role (and is_active) from the database, so a role
change or deactivation takes effect on the user's very next call -- not on their next login. The
only thing the token proves is "this is user X"; everything about what X is currently allowed to
do comes fresh from the users table.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

import bcrypt
import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from contracts.models import ErrorCode

from .errors import ApiError
from .settings import Settings

Role = Literal["viewer", "analyst", "admin"]

JWT_ALGORITHM = "HS256"
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class User:
    id: str
    role: Role


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        # Malformed stored hash: never 500 on a login attempt, just fail it like a wrong password.
        return False


def create_access_token(user_id: str, settings: Settings) -> tuple[str, int]:
    """Returns (token, expires_in_seconds). The token's only claim about identity is `sub`.

    Uses real wall-clock time, deliberately NOT store.now(): a JWT's iat/exp are checked by the
    JWT library against the real clock (jwt.decode has no way to take a fake one), so issuing a
    token against an app's test-injectable clock would make it expire against the wrong clock.
    """
    now = datetime.now(timezone.utc)
    ttl = timedelta(hours=settings.jwt_access_token_hours)
    expires_at = now + ttl
    payload = {"sub": user_id, "iat": int(now.timestamp()), "exp": int(expires_at.timestamp())}
    token = jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)
    return token, int(ttl.total_seconds())


def _decode_token(token: str, settings: Settings) -> str:
    """Returns the user id (`sub`). Raises ApiError(401) for any expired/invalid/malformed token."""
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED, "Your session has expired, please sign in again")
    except jwt.InvalidTokenError:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED, "Invalid authentication token")
    user_id = claims.get("sub")
    if not isinstance(user_id, str) or not user_id:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED, "Invalid authentication token")
    return user_id


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
) -> User:
    if credentials is None:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED, "Sign in required")
    settings: Settings = request.app.state.settings
    user_id = _decode_token(credentials.credentials, settings)

    store = request.app.state.store
    record = store.get_user(user_id)
    if record is None:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED, "Account no longer exists")
    _, role, is_active = record
    if not is_active:
        raise ApiError(401, ErrorCode.UNAUTHENTICATED, "This account has been deactivated")
    return User(id=user_id, role=role)


def require_roles(user: User, allowed: set[str]) -> None:
    if user.role not in allowed:
        raise ApiError(403, ErrorCode.FORBIDDEN, "Your role is not allowed to do this")
