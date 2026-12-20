"""Health check endpoints for liveness and dependency readiness."""

from datetime import UTC, datetime

import redis.asyncio as redis_async
from fastapi import APIRouter, Response, status

from app.api.deps import AppSettings
from app.core.logging import get_logger
from app.db.session import check_database_health
from app.schemas.health import (
    DependencyStatus,
    HealthAIResponse,
    HealthLiveResponse,
    HealthReadyResponse,
)

router = APIRouter(prefix="/health", tags=["Health"])
logger = get_logger(__name__)


async def _check_redis_health(redis_url: str) -> tuple[bool, str | None]:
    """Verify Redis connectivity with a short timeout PING."""
    client = redis_async.from_url(redis_url, socket_connect_timeout=1.5, socket_timeout=1.5)
    try:
        pong = await client.ping()
        return bool(pong), None
    except Exception as exc:
        return False, str(exc)
    finally:
        await client.aclose()


@router.get("/live", response_model=HealthLiveResponse, status_code=status.HTTP_200_OK)
async def liveness(settings: AppSettings) -> HealthLiveResponse:
    """Process liveness probe (does not require external backing services)."""
    return HealthLiveResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(UTC),
    )


@router.get("/ready", response_model=HealthReadyResponse)
async def readiness(response: Response, settings: AppSettings) -> HealthReadyResponse:
    """Dependency readiness probe checking PostgreSQL, pgvector, and Redis."""
    db_ok, pgvector_ok, db_error = await check_database_health()
    redis_ok, redis_error = await _check_redis_health(settings.redis_url)

    checks = {
        "database": DependencyStatus(
            status="up" if db_ok else "down",
            detail="PostgreSQL connection verified" if db_ok else db_error,
        ),
        "pgvector": DependencyStatus(
            status="up" if (db_ok and pgvector_ok) else "down",
            detail=(
                "pgvector extension enabled"
                if (db_ok and pgvector_ok)
                else (db_error or "pgvector extension not installed")
            ),
        ),
        "redis": DependencyStatus(
            status="up" if redis_ok else "down",
            detail="Redis PING succeeded" if redis_ok else redis_error,
        ),
    }

    is_ready = db_ok and pgvector_ok and redis_ok
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        logger.warning(
            "Readiness probe degraded",
            extra={"checks": {k: v.status for k, v in checks.items()}},
        )

    return HealthReadyResponse(
        status="ready" if is_ready else "degraded",
        service=settings.app_name,
        version=settings.app_version,
        timestamp=datetime.now(UTC),
        checks=checks,
    )


@router.get("/ai", response_model=HealthAIResponse, status_code=status.HTTP_200_OK)
async def ai_diagnostics(settings: AppSettings) -> HealthAIResponse:
    """Report non-secret OpenAI & embedding configuration status."""
    configured = settings.is_openai_configured
    return HealthAIResponse(
        openai_configured=configured,
        openai_model=settings.openai_chat_model,
        embedding_model=settings.embedding_model_name,
        detail=(
            f"OpenAI API key detected for model '{settings.openai_chat_model}'."
            if configured
            else (
                "OPENAI_API_KEY is not configured; "
                "summaries and live RAG synthesis require a valid key."
            )
        ),
    )
