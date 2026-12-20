"""Unit tests for production config validation, security response headers, and auth rate limits."""

import pytest
from app.core.config import Settings
from app.main import create_app
from httpx import ASGITransport, AsyncClient


def test_production_config_rejects_default_secret_and_wildcard_cors() -> None:
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(
            app_env="production",
            debug=False,
            secret_key="dev-only-insecure-secret-key-change-before-production-0123456789",
            cors_origins=["https://vault.example.com"],
        )

    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(
            app_env="staging",
            debug=False,
            secret_key="replace-with-64-char-cryptographically-random-secret-key",
            cors_origins=["https://vault.example.com"],
        )

    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(
            app_env="production",
            debug=False,
            secret_key="aB3$kL9!mN2@pQ5#rS8&tV1*wX4^zY7+",
            cors_origins=["*"],
        )

    with pytest.raises(ValueError, match="DEBUG"):
        Settings(
            app_env="production",
            debug=True,
            secret_key="aB3$kL9!mN2@pQ5#rS8&tV1*wX4^zY7+",
            cors_origins=["https://vault.example.com"],
        )

    valid = Settings(
        app_env="production",
        debug=False,
        secret_key="aB3$kL9!mN2@pQ5#rS8&tV1*wX4^zY7+",
        cors_origins=["https://vault.example.com"],
    )
    assert valid.app_env == "production"


@pytest.mark.asyncio
async def test_security_headers_and_auth_rate_limiting(tmp_path) -> None:
    settings = Settings(
        app_env="test",
        debug=True,
        secret_key="test-secret-key-for-security-headers-and-rate-limit-123456",
        upload_storage_dir=tmp_path / "uploads",
        auth_rate_limit_enabled=True,
        auth_rate_limit_max_attempts=2,
        auth_rate_limit_window_seconds=60,
    )
    app = create_app(settings=settings)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        live = await client.get("/api/v1/health/live")
        assert live.status_code == 200
        assert live.headers["X-Content-Type-Options"] == "nosniff"
        assert live.headers["X-Frame-Options"] == "DENY"
        assert live.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert "X-Request-ID" in live.headers

        # Two password-reset requests within window succeed; the third hits HTTP 429.
        r1 = await client.post(
            "/api/v1/auth/password-reset/request",
            json={"email": "nobody@example.com"},
        )
        assert r1.status_code == 200
        assert r1.headers["Cache-Control"] == "no-store"

        r2 = await client.post(
            "/api/v1/auth/password-reset/request",
            json={"email": "nobody@example.com"},
        )
        assert r2.status_code == 200

        r3 = await client.post(
            "/api/v1/auth/password-reset/request",
            json={"email": "nobody@example.com"},
        )
        assert r3.status_code == 429
        assert r3.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
