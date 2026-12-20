"""Sliding/fixed-window rate limiting for sensitive authentication endpoints."""

import threading
import time
from collections import deque

import redis.asyncio as redis_async
from fastapi import Request

from app.api.deps import AppSettings
from app.core.exceptions import RateLimitError
from app.core.logging import get_logger

logger = get_logger(__name__)


class _InMemoryRateStore:
    """Thread-safe fallback store bound to a FastAPI app instance."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._buckets: dict[str, deque[float]] = {}

    def increment_and_check(self, key: str, *, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                retry_after = max(1, int(window_seconds - (now - bucket[0])))
                return False, retry_after
            bucket.append(now)
            return True, 0


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip() or "unknown"
    return request.client.host if request.client else "unknown"


async def enforce_auth_rate_limit(request: Request, settings: AppSettings) -> None:
    """Enforce per-IP rate limit on sensitive authentication endpoints."""
    if not settings.auth_rate_limit_enabled:
        return

    limit = settings.auth_rate_limit_max_attempts
    window = settings.auth_rate_limit_window_seconds
    ip = _client_ip(request)
    route_key = request.url.path
    bucket_key = f"pdiv:rl:auth:{route_key}:{ip}"

    # Use Redis in shared/multi-worker deployments when available; fallback to per-app store.
    if settings.app_env != "test":
        client = redis_async.from_url(
            settings.redis_url,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )
        try:
            count = await client.incr(bucket_key)
            if count == 1:
                await client.expire(bucket_key, window)
            if count > limit:
                raise RateLimitError(
                    "Too many authentication attempts. Please try again later.",
                    details={"retry_after_seconds": window},
                )
            return
        except RateLimitError:
            raise
        except Exception as exc:
            logger.debug("Redis rate-limit check fell back to memory store: %s", exc)
        finally:
            await client.aclose()

    store: _InMemoryRateStore | None = getattr(request.app.state, "_auth_rate_store", None)
    if store is None:
        store = _InMemoryRateStore()
        request.app.state._auth_rate_store = store

    allowed, retry_after = store.increment_and_check(
        bucket_key,
        limit=limit,
        window_seconds=window,
    )
    if not allowed:
        raise RateLimitError(
            "Too many authentication attempts. Please try again later.",
            details={"retry_after_seconds": retry_after},
        )
