"""Celery application configuration backed by Redis broker and result backend."""

from celery import Celery
from celery.signals import worker_ready

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


@worker_ready.connect
def _log_worker_ai_readiness(**_kwargs: object) -> None:
    """Log non-secret AI configuration diagnostics once Celery worker is ready."""
    settings = get_settings()
    logger.info(
        "Celery worker configuration loaded",
        extra={
            "openai_configured": settings.is_openai_configured,
            "openai_model": settings.openai_chat_model,
            "embedding_model": settings.embedding_model_name,
        },
    )


def create_celery_app() -> Celery:
    """Create and configure the Celery application instance."""
    settings = get_settings()
    app = Celery(
        "pdiv_worker",
        broker=settings.celery_broker_url,
        backend=settings.celery_result_backend,
        include=["app.workers.tasks.document_tasks"],
    )
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        broker_connection_retry_on_startup=True,
        result_expires=3600,
        task_default_queue="pdiv.default",
        task_routes={
            "app.workers.tasks.document_tasks.*": {"queue": "pdiv.ingestion"},
        },
    )
    return app


celery_app = create_celery_app()
