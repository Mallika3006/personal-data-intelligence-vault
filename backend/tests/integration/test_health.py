"""Integration tests for health endpoints and request ID middleware."""

from app.api.v1.routes import health as health_route
from httpx import AsyncClient


async def test_liveness_returns_ok_and_request_id(async_client: AsyncClient) -> None:
    response = await async_client.get(
        "/api/v1/health/live",
        headers={"X-Request-ID": "trace-live-1"},
    )
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "trace-live-1"
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["environment"] == "test"


async def test_readiness_ready_when_dependencies_up(
    async_client: AsyncClient, monkeypatch
) -> None:
    async def mock_db_health():
        return True, True, None

    async def mock_redis_health(_url: str):
        return True, None

    monkeypatch.setattr(health_route, "check_database_health", mock_db_health)
    monkeypatch.setattr(health_route, "_check_redis_health", mock_redis_health)

    response = await async_client.get("/api/v1/health/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["checks"]["database"]["status"] == "up"
    assert payload["checks"]["pgvector"]["status"] == "up"
    assert payload["checks"]["redis"]["status"] == "up"


async def test_readiness_returns_503_when_dependency_down(
    async_client: AsyncClient, monkeypatch
) -> None:
    async def mock_db_health():
        return True, False, "pgvector extension not installed"

    async def mock_redis_health(_url: str):
        return False, "Connection refused"

    monkeypatch.setattr(health_route, "check_database_health", mock_db_health)
    monkeypatch.setattr(health_route, "_check_redis_health", mock_redis_health)

    response = await async_client.get("/api/v1/health/ready")
    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["checks"]["database"]["status"] == "up"
    assert payload["checks"]["pgvector"]["status"] == "down"
    assert payload["checks"]["redis"]["status"] == "down"
