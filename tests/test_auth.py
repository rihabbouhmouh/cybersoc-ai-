"""Authentication tests (Step 8). Run from the repository root:  python -m pytest -q"""
from datetime import timedelta

import jwt
import pytest

from _backend_support import NOW, app, client, clock, db_kind, empty_engine, store  # noqa: F401
from backend.auth import JWT_ALGORITHM, User, get_current_user, hash_password, verify_password
from contracts.models import ErrorCode

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"


def error_code(response) -> str:
    return response.json()["error"]["code"]


def login(client, username: str, password: str):
    return client.post(LOGIN, json={"username": username, "password": password})


# ---- passwords -------------------------------------------------------------------------------

def test_hash_and_verify_password_roundtrip():
    hashed = hash_password("correct horse battery staple")
    assert hashed != "correct horse battery staple"
    assert verify_password("correct horse battery staple", hashed)
    assert not verify_password("wrong password", hashed)


def test_verify_password_never_raises_on_a_malformed_hash():
    assert not verify_password("anything", "not-a-real-bcrypt-hash")


# ---- login -------------------------------------------------------------------------------------

def test_login_with_seeded_dev_accounts(app, client):
    """The three dev accounts seeded by migration 0005 are real, usable accounts."""
    app.dependency_overrides.pop(get_current_user, None)  # exercise the real auth path
    for username, password, role in [
        ("analyst-01", "analyst-dev-pass", "analyst"),
        ("admin-01", "admin-dev-pass", "admin"),
        ("viewer-01", "viewer-dev-pass", "viewer"),
    ]:
        r = login(client, username, password)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["user_id"] == username
        assert body["role"] == role
        assert body["token_type"] == "bearer"
        assert body["expires_in_seconds"] == int(timedelta(hours=8).total_seconds())
        assert body["access_token"]


def test_login_rejects_wrong_password(app, client):
    app.dependency_overrides.pop(get_current_user, None)
    r = login(client, "analyst-01", "not-the-password")
    assert r.status_code == 401 and error_code(r) == "UNAUTHENTICATED"


def test_login_rejects_unknown_username(app, client):
    app.dependency_overrides.pop(get_current_user, None)
    r = login(client, "nobody-at-all", "whatever")
    assert r.status_code == 401 and error_code(r) == "UNAUTHENTICATED"


def test_login_rejects_a_deactivated_account(app, client, store):
    app.dependency_overrides.pop(get_current_user, None)
    with store.session() as s:
        from backend.db import models as m
        s.get(m.UserRow, "viewer-01").is_active = False
    r = login(client, "viewer-01", "viewer-dev-pass")
    assert r.status_code == 401 and error_code(r) == "UNAUTHENTICATED"


# ---- protected routes without a token ----------------------------------------------------------

def test_protected_route_401s_without_a_token(app, client):
    app.dependency_overrides.pop(get_current_user, None)
    r = client.get("/api/v1/incidents")
    assert r.status_code == 401 and error_code(r) == "UNAUTHENTICATED"


def test_protected_route_401s_with_a_garbage_token(app, client):
    app.dependency_overrides.pop(get_current_user, None)
    r = client.get("/api/v1/incidents", headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code == 401 and error_code(r) == "UNAUTHENTICATED"


def test_health_stays_open_without_a_token(app, client):
    app.dependency_overrides.pop(get_current_user, None)
    assert client.get("/api/v1/health").status_code == 200


def test_ingest_alert_stays_open_without_a_token(app, client):
    """The alert simulator / Wazuh webhook is a different actor, not a SOC-user account (Step 8
    leaves its own authentication out of scope -- see the route's comment)."""
    import json

    from _backend_support import ROOT
    app.dependency_overrides.pop(get_current_user, None)
    data = json.loads((ROOT / "contracts" / "examples" / "alert_event.json").read_text(encoding="utf-8"))
    data["event_id"] = "evt-auth-test-1"
    data["alert"]["external_id"] = "wazuh-auth-test-1"
    r = client.post("/api/v1/alerts", json=data)
    assert r.status_code == 202


# ---- a real token end-to-end --------------------------------------------------------------------

def test_a_real_token_authenticates_and_me_reports_identity(app, client):
    app.dependency_overrides.pop(get_current_user, None)
    token = login(client, "analyst-01", "analyst-dev-pass").json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    me = client.get(ME, headers=headers)
    assert me.status_code == 200
    assert me.json()["user_id"] == "analyst-01"
    assert me.json()["role"] == "analyst"

    assert client.get("/api/v1/incidents", headers=headers).status_code == 200


def test_expired_token_is_rejected(app, client, store):
    app.dependency_overrides.pop(get_current_user, None)
    settings = app.state.settings
    expired_claims = {"sub": "analyst-01", "iat": 0, "exp": 1}  # 1970, long expired
    token = jwt.encode(expired_claims, settings.jwt_secret, algorithm=JWT_ALGORITHM)
    r = client.get(ME, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401 and error_code(r) == "UNAUTHENTICATED"


def test_token_signed_with_the_wrong_secret_is_rejected(app, client):
    app.dependency_overrides.pop(get_current_user, None)
    token = jwt.encode({"sub": "analyst-01", "exp": 9999999999}, "some-other-secret", algorithm=JWT_ALGORITHM)
    r = client.get(ME, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401 and error_code(r) == "UNAUTHENTICATED"


def test_token_for_a_deleted_user_is_rejected(app, client, store):
    app.dependency_overrides.pop(get_current_user, None)
    settings = app.state.settings
    token = jwt.encode({"sub": "no-such-user", "exp": 9999999999}, settings.jwt_secret, algorithm=JWT_ALGORITHM)
    r = client.get(ME, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401 and error_code(r) == "UNAUTHENTICATED"


# ---- role is re-read live from the database, never trusted from the token -----------------------

def test_role_change_takes_effect_on_the_very_next_request_without_a_new_login(app, client, store):
    """The whole point of re-reading the role every time instead of trusting the JWT: a promotion or
    demotion is live immediately, not only after the user logs in again."""
    app.dependency_overrides.pop(get_current_user, None)
    token = login(client, "viewer-01", "viewer-dev-pass").json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(ME, headers=headers).json()["role"] == "viewer"

    from backend.db import models as m
    with store.session() as s:
        s.get(m.UserRow, "viewer-01").role = "admin"

    # Same token, no new login -- the role the server now reports has already changed.
    assert client.get(ME, headers=headers).json()["role"] == "admin"


def test_deactivation_takes_effect_on_the_very_next_request(app, client, store):
    app.dependency_overrides.pop(get_current_user, None)
    token = login(client, "viewer-01", "viewer-dev-pass").json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get(ME, headers=headers).status_code == 200

    from backend.db import models as m
    with store.session() as s:
        s.get(m.UserRow, "viewer-01").is_active = False

    r = client.get(ME, headers=headers)
    assert r.status_code == 401 and error_code(r) == "UNAUTHENTICATED"


# ---- store methods directly ----------------------------------------------------------------------

def test_store_get_user(store):
    assert store.get_user("analyst-01") == ("analyst-01", "analyst", True)
    assert store.get_user("no-such-user") is None


def test_store_get_user_by_username(store):
    record = store.get_user_by_username("admin-01")
    assert record is not None
    user_id, password_hash, role, is_active = record
    assert (user_id, role, is_active) == ("admin-01", "admin", True)
    assert verify_password("admin-dev-pass", password_hash)
    assert store.get_user_by_username("no-such-username") is None


# ---- existing role-gated behavior (gate.py, require_roles) is unaffected -------------------------

def test_require_roles_still_blocks_a_disallowed_role(app, client):
    """Unchanged from before Step 8: gate.py and the route-level require_roles calls needed no
    changes at all, because they already worked off whatever get_current_user() returned."""
    app.dependency_overrides[get_current_user] = lambda: User(id="viewer-01", role="viewer")
    r = client.post("/api/v1/incidents/inc-001/investigations", headers={"Idempotency-Key": "key-12345678"})
    assert r.status_code == 403 and error_code(r) == "FORBIDDEN"
