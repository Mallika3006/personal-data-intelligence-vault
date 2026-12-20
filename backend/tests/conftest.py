"""Shared Pytest fixtures for unit and integration tests."""

import os
from collections.abc import AsyncGenerator

import pytest
from app.core.config import Settings, get_settings
from app.db.session import dispose_engines
from app.main import create_app
from httpx import ASGITransport, AsyncClient


@pytest.fixture
def test_settings(tmp_path) -> Settings:
    """Provide isolated Settings for tests without mutating cached global settings."""
    return Settings(
        app_env="test",
        debug=True,
        secret_key="test-secret-key-for-automated-tests-only-1234567890",
        log_level="WARNING",
        log_format="json",
        upload_storage_dir=tmp_path / "uploads",
        postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
        postgres_port=int(os.getenv("POSTGRES_PORT", "5432")),
        postgres_db=os.getenv("POSTGRES_DB", "pdiv_db"),
        postgres_user=os.getenv("POSTGRES_USER", "pdiv_user"),
        postgres_password=os.getenv("POSTGRES_PASSWORD", "pdiv_password"),
        redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
    )


@pytest.fixture
async def async_client(test_settings: Settings) -> AsyncGenerator[AsyncClient, None]:
    """Yield an AsyncClient wired to a fresh FastAPI test app."""
    get_settings.cache_clear()
    await dispose_engines()
    app = create_app(settings=test_settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await dispose_engines()
    get_settings.cache_clear()
