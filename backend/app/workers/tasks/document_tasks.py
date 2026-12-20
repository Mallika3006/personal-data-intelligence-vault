"""Celery background tasks for idempotent document extraction, cleaning, and chunking."""

import uuid
from datetime import UTC, datetime

from celery.exceptions import Retry
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError

from app.ai.embeddings import EmbeddingService, get_embedding_service
from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.db.session import get_sync_session_factory
from app.models.audit import AuditLog
from app.models.document import Document, DocumentChunk
from app.models.job import ProcessingJob
from app.rag.chunker import DocumentChunker
from app.rag.extractors import DocumentExtractionError, extract_document_bytes
from app.services.storage_service import LocalObjectStorage
from app.workers.celery_app import celery_app

logger = get_logger(__name__)

_TRANSIENT_EXCEPTIONS = (OperationalError, TimeoutError, ConnectionError, OSError)


def _update_job_progress(
    *,
    job_id: uuid.UUID,
    status: str,
    stage: str,
    progress_pct: int,
) -> None:
    """Persist intermediate job stage and progress in a short transaction."""
    session_factory = get_sync_session_factory()
    with session_factory() as session:
        job = session.get(ProcessingJob, job_id)
        if job is None:
            return
        job.status = status
        job.current_stage = stage
        job.progress_pct = progress_pct
        session.commit()


def _mark_permanent_failure(
    *,
    document_id: uuid.UUID,
    job_id: uuid.UUID,
    error_code: str,
    error_message: str,
) -> None:
    """Record terminal processing failure on both ProcessingJob and Document."""
    now = datetime.now(UTC)
    session_factory = get_sync_session_factory()
    with session_factory() as session:
        job = session.get(ProcessingJob, job_id)
        doc = session.get(Document, document_id)
        user_id = doc.user_id if doc is not None else (job.user_id if job is not None else None)

        if job is not None:
            job.status = "failed"
            job.current_stage = "failed"
            job.error_code = error_code[:64]
            job.error_message = error_message[:4000]
            job.completed_at = now
        if doc is not None:
            doc.processing_status = "failed"
            doc.processing_error = error_message[:4000]
        if user_id is not None:
            session.add(
                AuditLog(
                    user_id=user_id,
                    action="document.processing_failed",
                    status="failure",
                    resource_type="document",
                    resource_id=document_id,
                    details={"job_id": str(job_id), "error_code": error_code},
                )
            )
        session.commit()


def execute_document_processing(
    *,
    document_id: uuid.UUID,
    job_id: uuid.UUID,
    celery_task_id: str | None = None,
    embedding_service: EmbeddingService | None = None,
) -> dict[str, object]:
    """Run idempotent extraction -> cleaning -> chunking pipeline synchronously.

    Separated from the Celery task wrapper so unit/integration tests and worker
    processes share the exact same deterministic state machine.
    """
    settings = get_settings()
    storage = LocalObjectStorage(settings.upload_storage_dir)
    session_factory = get_sync_session_factory()
    now = datetime.now(UTC)

    # 1. Acquire job & document state atomically; enforce idempotency.
    with session_factory() as session:
        job = session.execute(
            select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update()
        ).scalar_one_or_none()
        doc = session.execute(
            select(Document).where(Document.id == document_id).with_for_update()
        ).scalar_one_or_none()

        if doc is None or job is None:
            if job is not None and job.status != "failed":
                job.status = "failed"
                job.error_code = "DOCUMENT_NOT_FOUND"
                job.error_message = "Target document no longer exists."
                job.completed_at = now
                session.commit()
            return {"status": "skipped", "reason": "missing_document_or_job"}

        if job.status in {"completed", "cancelled"}:
            return {"status": "already_completed", "job_id": str(job_id)}

        if (
            job.job_type == "ingest"
            and doc.processing_status == "completed"
            and doc.chunk_count > 0
        ):
            job.status = "completed"
            job.current_stage = "completed"
            job.progress_pct = 100
            job.completed_at = now
            session.commit()
            return {"status": "already_completed", "job_id": str(job_id)}

        job.status = "running"
        job.current_stage = "extracting"
        job.progress_pct = 15
        job.attempt_count += 1
        job.started_at = job.started_at or now
        job.error_code = None
        job.error_message = None
        if celery_task_id:
            job.celery_task_id = celery_task_id

        doc.processing_status = "processing"
        doc.processing_error = None

        storage_path = doc.storage_path
        file_extension = doc.file_extension
        user_id = doc.user_id
        session.commit()

    # 2. Read file bytes & extract text with page provenance.
    raw_bytes = storage.read_bytes(storage_path)
    extraction = extract_document_bytes(extension=file_extension, data=raw_bytes)

    _update_job_progress(
        job_id=job_id,
        status="running",
        stage="chunking",
        progress_pct=60,
    )

    # 3. Chunk segments using configured target tokens & overlap.
    chunker = DocumentChunker(
        target_tokens=settings.chunk_target_tokens,
        overlap_tokens=settings.chunk_overlap_tokens,
    )
    chunks = chunker.chunk_segments(extraction.segments)
    if not chunks:
        raise DocumentExtractionError(
            "EMPTY_CHUNKS",
            "Document produced zero valid text chunks after cleaning.",
            retryable=False,
        )

    _update_job_progress(
        job_id=job_id,
        status="running",
        stage="embedding",
        progress_pct=75,
    )

    # 4. Generate 384-d embeddings via BAAI/bge-small-en-v1.5.
    embedder = embedding_service or get_embedding_service(settings)
    vectors = embedder.embed_documents([chunk.content for chunk in chunks])
    if len(vectors) != len(chunks):
        raise DocumentExtractionError(
            "EMBEDDING_COUNT_MISMATCH",
            "Generated embedding count does not match chunk count.",
            retryable=True,
        )

    _update_job_progress(
        job_id=job_id,
        status="running",
        stage="indexing",
        progress_pct=90,
    )

    # 5. Atomically replace stale chunks (idempotent across retries & reprocessing)
    #    and update document + job completion state.
    completed_at = datetime.now(UTC)
    with session_factory() as session:
        doc = session.execute(
            select(Document).where(Document.id == document_id).with_for_update()
        ).scalar_one_or_none()
        job = session.execute(
            select(ProcessingJob).where(ProcessingJob.id == job_id).with_for_update()
        ).scalar_one_or_none()
        if doc is None or job is None:
            return {"status": "skipped", "reason": "deleted_during_processing"}

        session.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
        session.flush()

        chunk_rows = [
            DocumentChunk(
                document_id=document_id,
                user_id=user_id,
                chunk_index=chunk.chunk_index,
                page_number=chunk.page_number,
                page_end=chunk.page_end,
                section_title=chunk.section_title,
                content=chunk.content,
                token_count=chunk.token_count,
                char_count=chunk.char_count,
                embedding=vector,
                metadata_={
                    "source_extension": file_extension,
                    "embedding_model": settings.embedding_model_name,
                },
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        session.add_all(chunk_rows)

        doc.page_count = extraction.page_count
        doc.word_count = extraction.word_count
        doc.chunk_count = len(chunk_rows)
        doc.extracted_text_preview = extraction.preview
        doc.processing_status = "completed"
        doc.processing_error = None

        job.status = "completed"
        job.current_stage = "completed"
        job.progress_pct = 100
        job.completed_at = completed_at

        session.add(
            AuditLog(
                user_id=user_id,
                action="document.processed",
                status="success",
                resource_type="document",
                resource_id=document_id,
                details={
                    "job_id": str(job_id),
                    "page_count": extraction.page_count,
                    "word_count": extraction.word_count,
                    "chunk_count": len(chunk_rows),
                },
            )
        )
        session.commit()

    logger.info(
        "Document processing completed",
        extra={
            "document_id": str(document_id),
            "job_id": str(job_id),
            "chunk_count": len(chunks),
            "page_count": extraction.page_count,
        },
    )
    return {
        "status": "completed",
        "document_id": str(document_id),
        "job_id": str(job_id),
        "chunk_count": len(chunks),
    }


@celery_app.task(
    bind=True,
    name="app.workers.tasks.document_tasks.process_document_task",
    max_retries=3,
    acks_late=True,
)
def process_document_task(self, document_id: str, job_id: str) -> dict[str, object]:
    """Celery task wrapper with exponential backoff retries and permanent failure capture."""
    doc_uuid = uuid.UUID(document_id)
    job_uuid = uuid.UUID(job_id)

    try:
        return execute_document_processing(
            document_id=doc_uuid,
            job_id=job_uuid,
            celery_task_id=getattr(self.request, "id", None),
        )
    except DocumentExtractionError as exc:
        if exc.retryable and self.request.retries < self.max_retries:
            countdown = min(60, 2 ** (self.request.retries + 1))
            raise self.retry(exc=exc, countdown=countdown) from exc
        _mark_permanent_failure(
            document_id=doc_uuid,
            job_id=job_uuid,
            error_code=exc.error_code,
            error_message=exc.message,
        )
        return {"status": "failed", "error_code": exc.error_code}
    except NotFoundError as exc:
        _mark_permanent_failure(
            document_id=doc_uuid,
            job_id=job_uuid,
            error_code=exc.code,
            error_message=exc.message,
        )
        return {"status": "failed", "error_code": exc.code}
    except _TRANSIENT_EXCEPTIONS as exc:
        if self.request.retries < self.max_retries:
            countdown = min(60, 2 ** (self.request.retries + 1))
            session_factory = get_sync_session_factory()
            with session_factory() as session:
                job = session.get(ProcessingJob, job_uuid)
                if job is not None:
                    job.status = "queued"
                    job.current_stage = "retrying"
                    job.error_code = type(exc).__name__
                    job.error_message = str(exc)[:4000]
                    session.commit()
            raise self.retry(exc=exc, countdown=countdown) from exc

        _mark_permanent_failure(
            document_id=doc_uuid,
            job_id=job_uuid,
            error_code="TRANSIENT_RETRIES_EXHAUSTED",
            error_message=str(exc),
        )
        return {"status": "failed", "error_code": "TRANSIENT_RETRIES_EXHAUSTED"}
    except Retry:
        raise
    except Exception as exc:
        logger.exception("Unexpected document processing failure", exc_info=exc)
        _mark_permanent_failure(
            document_id=doc_uuid,
            job_id=job_uuid,
            error_code="PROCESSING_ERROR",
            error_message=str(exc),
        )
        return {"status": "failed", "error_code": "PROCESSING_ERROR"}
