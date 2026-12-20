"""Integration tests for auth flows, token rotation, password reset, and user isolation."""

import os
import uuid
from collections.abc import AsyncGenerator
from datetime import timedelta

import pytest
from app.api.v1.routes import auth as auth_route
from app.core.config import Settings, get_settings
from app.db.session import dispose_engines, get_async_engine, get_async_session_factory
from app.main import create_app
from app.security.tokens import create_access_token
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with PostgreSQL running to execute DB integration tests.",
)


@pytest.fixture
async def db_client(
    test_settings: Settings,
) -> AsyncGenerator[tuple[AsyncClient, list[tuple[str, str]], Settings], None]:
    """Provide an AsyncClient backed by live PostgreSQL with clean per-test tables."""
    captured_resets: list[tuple[str, str]] = []

    def capture_notifier(email: str, raw_token: str) -> None:
        captured_resets.append((email, raw_token))

    # Sync global get_settings override via monkeypatch-free env + clean engine lifecycle
    os.environ["POSTGRES_HOST"] = test_settings.postgres_host
    os.environ["POSTGRES_PORT"] = str(test_settings.postgres_port)
    os.environ["POSTGRES_DB"] = test_settings.postgres_db
    os.environ["POSTGRES_USER"] = test_settings.postgres_user
    os.environ["POSTGRES_PASSWORD"] = test_settings.postgres_password
    get_settings.cache_clear()
    await dispose_engines()

    engine = get_async_engine()
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE audit_logs, users RESTART IDENTITY CASCADE"))

    app = create_app(settings=test_settings)
    app.dependency_overrides[auth_route.get_reset_notifier] = lambda: capture_notifier

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, captured_resets, test_settings

    app.dependency_overrides.clear()
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE audit_logs, users RESTART IDENTITY CASCADE"))
    await dispose_engines()
    get_settings.cache_clear()


async def _register_user(
    client: AsyncClient,
    *,
    email: str,
    password: str = "SecurePass123!",
    full_name: str = "Test User",
) -> dict:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert res.status_code == 201, res.text
    return res.json()


async def test_register_login_me_and_duplicate_email(db_client) -> None:
    client, _, _ = db_client

    reg = await _register_user(client, email="Alice@Example.com", full_name="Alice Vault")
    assert reg["user"]["email"] == "alice@example.com"
    assert reg["tokens"]["token_type"] == "bearer"

    # Case-insensitive duplicate email check
    dup = await client.post(
        "/api/v1/auth/register",
        json={"email": "alice@example.com", "password": "SecurePass123!", "full_name": "Alice 2"},
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"

    # Login succeeds
    login_ok = await client.post(
        "/api/v1/auth/login",
        json={"email": "ALICE@example.com", "password": "SecurePass123!"},
    )
    assert login_ok.status_code == 200
    access_token = login_ok.json()["tokens"]["access_token"]

    # Protected /auth/me and /users/me succeed
    me_res = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "alice@example.com"
    assert me_res.json()["last_login_at"] is not None

    # Wrong password rejected
    bad_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "WrongPassword123!"},
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["error"]["code"] == "INVALID_CREDENTIALS"


async def test_invalid_missing_expired_and_inactive_tokens_rejected(db_client) -> None:
    client, _, settings = db_client

    # Missing token
    no_auth = await client.get("/api/v1/auth/me")
    assert no_auth.status_code == 401

    # Malformed token
    bad_auth = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer not-a-real-jwt"},
    )
    assert bad_auth.status_code == 401

    reg = await _register_user(client, email="bob@example.com")
    user_id = uuid.UUID(reg["user"]["id"])

    # Expired token
    expired_jwt, _ = create_access_token(
        user_id=user_id,
        email="bob@example.com",
        role="user",
        settings=settings,
        expires_delta=timedelta(seconds=-30),
    )
    exp_res = await client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {expired_jwt}"},
    )
    assert exp_res.status_code == 401

    # Deactivated user blocked
    session_factory = get_async_session_factory()
    async with session_factory() as session:
        await session.execute(
            text("UPDATE users SET is_active = false WHERE id = :uid"),
            {"uid": user_id},
        )
        await session.commit()

    active_token = reg["tokens"]["access_token"]
    blocked_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {active_token}"},
    )
    assert blocked_me.status_code == 403
    assert blocked_me.json()["error"]["code"] == "ACCOUNT_INACTIVE"

    blocked_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "bob@example.com", "password": "SecurePass123!"},
    )
    assert blocked_login.status_code == 403


async def test_refresh_token_rotation_reuse_detection_and_logout(db_client) -> None:
    client, _, _ = db_client

    reg = await _register_user(client, email="carol@example.com")
    refresh_1 = reg["tokens"]["refresh_token"]

    # First refresh rotates token cleanly
    rot_1 = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert rot_1.status_code == 200
    refresh_2 = rot_1.json()["refresh_token"]
    assert refresh_2 != refresh_1

    # Replaying already-rotated refresh_1 triggers reuse detection and revokes the family
    replay = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_1})
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "REFRESH_TOKEN_REUSED"

    # Now refresh_2 from the compromised family is also revoked
    post_compromise = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_2})
    assert post_compromise.status_code == 401

    # Fresh login + logout revokes new session
    login_2 = await client.post(
        "/api/v1/auth/login",
        json={"email": "carol@example.com", "password": "SecurePass123!"},
    )
    assert login_2.status_code == 200
    fresh_access = login_2.json()["tokens"]["access_token"]
    fresh_refresh = login_2.json()["tokens"]["refresh_token"]

    logout_res = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": fresh_refresh},
        headers={"Authorization": f"Bearer {fresh_access}"},
    )
    assert logout_res.status_code == 200

    after_logout = await client.post("/api/v1/auth/refresh", json={"refresh_token": fresh_refresh})
    assert after_logout.status_code == 401


async def test_password_reset_and_change_password_flows(db_client) -> None:
    client, captured_resets, _ = db_client

    reg = await _register_user(client, email="dave@example.com")
    old_refresh = reg["tokens"]["refresh_token"]
    access = reg["tokens"]["access_token"]

    # Unknown email still returns 200 without issuing a token
    unknown_req = await client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "nobody@example.com"},
    )
    assert unknown_req.status_code == 200
    assert len(captured_resets) == 0

    # Valid email issues reset token via notifier
    reset_req = await client.post(
        "/api/v1/auth/password-reset/request",
        json={"email": "dave@example.com"},
    )
    assert reset_req.status_code == 200
    assert len(captured_resets) == 1
    _, raw_reset_token = captured_resets[0]

    # Confirm reset with new password
    confirm_res = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": raw_reset_token, "new_password": "NewResetPass456!"},
    )
    assert confirm_res.status_code == 200

    # Single-use token cannot be reused
    reuse_reset = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": raw_reset_token, "new_password": "AnotherPass789!"},
    )
    assert reuse_reset.status_code == 401

    # Old refresh session was revoked on password reset
    old_refresh_attempt = await client.post(
        "/api/v1/auth/refresh",
        json={"refresh_token": old_refresh},
    )
    assert old_refresh_attempt.status_code == 401

    # Old password fails, new password succeeds
    old_pw_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "dave@example.com", "password": "SecurePass123!"},
    )
    assert old_pw_login.status_code == 401

    new_pw_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "dave@example.com", "password": "NewResetPass456!"},
    )
    assert new_pw_login.status_code == 200
    new_access = new_pw_login.json()["tokens"]["access_token"]

    # Authenticated password change rejects wrong current password, succeeds with correct one
    bad_change = await client.post(
        "/api/v1/users/me/change-password",
        json={"current_password": "WrongCurrent1!", "new_password": "FinalPass999!"},
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert bad_change.status_code == 401

    good_change = await client.post(
        "/api/v1/users/me/change-password",
        json={"current_password": "NewResetPass456!", "new_password": "FinalPass999!"},
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert good_change.status_code == 200
    assert access != ""  # kept for clarity


async def test_cross_user_isolation_on_sessions_logout_and_audit_logs(db_client) -> None:
    client, _, _ = db_client

    user_a = await _register_user(client, email="usera@example.com", full_name="User A")
    user_b = await _register_user(client, email="userb@example.com", full_name="User B")

    token_a = user_a["tokens"]["access_token"]
    refresh_a = user_a["tokens"]["refresh_token"]
    token_b = user_b["tokens"]["access_token"]

    # User A lists own sessions
    sessions_a = await client.get(
        "/api/v1/users/me/sessions",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert sessions_a.status_code == 200
    assert len(sessions_a.json()) == 1
    session_a_id = sessions_a.json()[0]["id"]

    # User B cannot revoke User A's session (404 IDOR guard)
    cross_delete = await client.delete(
        f"/api/v1/users/me/sessions/{session_a_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert cross_delete.status_code == 404

    # User B cannot logout User A's refresh token when authenticated as B
    cross_logout = await client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": refresh_a},
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert cross_logout.status_code == 403

    # User A's session and refresh token remain intact
    still_valid = await client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_a})
    assert still_valid.status_code == 200

    # User B updates profile; User A's audit logs must never include User B's actions
    await client.patch(
        "/api/v1/users/me",
        json={"full_name": "User B Updated", "preferences": {"theme": "dark"}},
        headers={"Authorization": f"Bearer {token_b}"},
    )
    logs_a = await client.get(
        "/api/v1/users/me/audit-logs",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert logs_a.status_code == 200
    actions_a = [item["action"] for item in logs_a.json()["items"]]
    assert "user.profile_updated" not in actions_a
    assert "auth.register" in actions_a
