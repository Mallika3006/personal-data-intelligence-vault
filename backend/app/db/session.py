"""PostgreSQL async and sync engine/session management and health probes."""

from collections.abc import AsyncGenerator, Generator
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


@lru_cache(maxsize=1)
def get_async_engine() -> AsyncEngine:
    """Create and cache the async SQLAlchemy engine for FastAPI."""
    settings = get_settings()
    return create_async_engine(
        settings.async_database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        connect_args={
            "server_settings": {
                "statement_timeout": str(settings.db_statement_timeout_ms),
            }
        },
    )


@lru_cache(maxsize=1)
def get_async_session_factory() -> async_sessionmaker[AsyncSession]:
    """Create and cache the async sessionmaker."""
    return async_sessionmaker(
        bind=get_async_engine(),
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


@lru_cache(maxsize=1)
def get_sync_engine() -> Engine:
    """Create and cache the sync SQLAlchemy engine for Alembic and Celery workers."""
    settings = get_settings()
    return create_engine(
        settings.sync_database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        connect_args={
            "options": f"-c statement_timeout={settings.db_statement_timeout_ms}",
        },
    )


@lru_cache(maxsize=1)
def get_sync_session_factory() -> sessionmaker[Session]:
    """Create and cache the sync sessionmaker."""
    return sessionmaker(
        bind=get_sync_engine(),
        class_=Session,
        expire_on_commit=False,
        autoflush=False,
    )


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async DB session per FastAPI request with safe rollback on error."""
    session_factory = get_async_session_factory()
    async with session_factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


def get_sync_session() -> Generator[Session, None, None]:
    """Yield a sync DB session for Celery workers or scripts."""
    session_factory = get_sync_session_factory()
    with session_factory() as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise


async def check_database_health() -> tuple[bool, bool, str | None]:
    """Verify PostgreSQL connectivity and pgvector extension installation.

    Returns (db_ok, pgvector_ok, error_message).
    """
    try:
        engine = get_async_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            ext_result = await conn.execute(
                text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
            )
            pgvector_ok = bool(ext_result.scalar())
            return True, pgvector_ok, None
    except Exception as exc:
        return False, False, str(exc)


async def dispose_engines() -> None:
    """Dispose cached async/sync engines on application shutdown."""
    if get_async_engine.cache_info().currsize > 0:
        await get_async_engine().dispose()
        get_async_engine.cache_clear()
        get_async_session_factory.cache_clear()
    if get_sync_engine.cache_info().currsize > 0:
        get_sync_engine().dispose()
        get_sync_engine.cache_clear()
        get_sync_session_factory.cache_clear()
