"""Document management service: upload, validation, storage, status, chunks, and reprocess."""

import uuid
from collections.abc import Callable, Iterator

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    ConflictError,
    NotFoundError,
    PayloadTooLargeError,
    ValidationError,
)
from app.core.logging import get_logger
from app.models.document import Document
from app.models.job import ProcessingJob
from app.models.user import User
from app.repositories.document_repository import DocumentRepository
from app.repositories.job_repository import JobRepository
from app.schemas.document import (
    DocumentListResponse,
    DocumentResponse,
    DocumentUpdateRequest,
    DocumentUploadError,
    DocumentUploadResponse,
)
from app.schemas.job import (
    DocumentChunkListResponse,
    DocumentChunkResponse,
    DocumentStatusResponse,
    ProcessingJobResponse,
)
from app.security.dependencies import ClientMetadata
from app.security.file_validation import sanitize_download_filename, validate_upload_bytes
from app.services.audit_service import AuditService
from app.services.storage_service import LocalObjectStorage, ObjectStorage
from app.workers.tasks.document_tasks import process_document_task

logger = get_logger(__name__)

TaskDispatcher = Callable[[uuid.UUID, uuid.UUID], str | None]


def default_task_dispatcher(document_id: uuid.UUID, job_id: uuid.UUID) -> str | None:
    """Enqueue document processing onto Celery/Redis; log gracefully if broker unavailable."""
    try:
        async_result = process_document_task.delay(str(document_id), str(job_id))
        return str(async_result.id) if async_result and async_result.id else None
    except Exception as exc:
        logger.warning(
            "Failed to enqueue Celery task onto broker; job remains queued for retry/reprocess",
            extra={
                "document_id": str(document_id),
                "job_id": str(job_id),
                "error": str(exc),
            },
        )
        return None


async def _read_upload_bounded(upload: UploadFile, max_bytes: int) -> bytes:
    """Read an uploaded file in chunks while enforcing a hard memory/size ceiling."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise PayloadTooLargeError(
                f"File exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
                code="FILE_TOO_LARGE",
            )
        chunks.append(chunk)
    return b"".join(chunks)


class DocumentService:
    """Coordinates document validation, isolated storage, DB records, and task dispatch."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage: ObjectStorage | None = None,
        task_dispatcher: TaskDispatcher | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.repo = DocumentRepository(session)
        self.jobs = JobRepository(session)
        self.audit = AuditService(session)
        self.storage = storage or LocalObjectStorage(settings.upload_storage_dir)
        self.task_dispatcher = task_dispatcher or default_task_dispatcher

    async def upload_documents(
        self,
        *,
        current_user: User,
        uploads: list[UploadFile],
        title_override: str | None,
        collection_id: uuid.UUID | None,
        client_meta: ClientMetadata,
    ) -> DocumentUploadResponse:
        if not uploads:
            raise ValidationError("At least one file must be provided.", code="NO_FILES_PROVIDED")

        if collection_id is not None:
            await self.repo.verify_collection_ownership(
                collection_id=collection_id,
                user_id=current_user.id,
            )

        max_bytes = self.settings.max_upload_size_mb * 1024 * 1024
        created_pairs: list[tuple[Document, ProcessingJob]] = []
        errors: list[DocumentUploadError] = []
        first_error: AppError | None = None
        saved_keys: list[str] = []

        try:
            for index, upload in enumerate(uploads):
                raw_name = upload.filename or f"file_{index}"
                try:
                    data = await _read_upload_bounded(upload, max_bytes=max_bytes)
                    validated = validate_upload_bytes(
                        raw_filename=upload.filename,
                        data=data,
                        settings=self.settings,
                    )
                except AppError as exc:
                    if len(uploads) == 1:
                        raise
                    if first_error is None:
                        first_error = exc
                    errors.append(
                        DocumentUploadError(
                            filename=raw_name,
                            code=exc.code,
                            message=exc.message,
                        )
                    )
                    continue

                doc_id = uuid.uuid4()
                storage_key = self.storage.save_bytes(
                    user_id=current_user.id,
                    document_id=doc_id,
                    extension=validated.extension,
                    data=validated.content,
                )
                saved_keys.append(storage_key)

                doc_title = (
                    title_override.strip()
                    if (title_override and title_override.strip() and len(uploads) == 1)
                    else validated.default_title
                )

                document, job = await self.repo.create_document_with_job(
                    document_id=doc_id,
                    user_id=current_user.id,
                    title=doc_title[:255],
                    original_filename=validated.original_filename,
                    file_extension=validated.extension,
                    mime_type=validated.mime_type,
                    file_size_bytes=validated.size_bytes,
                    sha256_checksum=validated.sha256_checksum,
                    storage_path=storage_key,
                    collection_id=collection_id,
                )
                await self.audit.record(
                    user_id=current_user.id,
                    action="document.upload",
                    status="success",
                    resource_type="document",
                    resource_id=document.id,
                    client_meta=client_meta,
                    details={
                        "filename": validated.original_filename,
                        "extension": validated.extension,
                        "size_bytes": validated.size_bytes,
                        "job_id": str(job.id),
                    },
                )
                created_pairs.append((document, job))

            if not created_pairs:
                if first_error is not None:
                    raise first_error
                raise ValidationError(
                    "No valid files were uploaded.",
                    code="UPLOAD_VALIDATION_FAILED",
                )

            await self.session.commit()
            for doc, _ in created_pairs:
                await self.session.refresh(doc)
        except Exception:
            await self.session.rollback()
            for key in saved_keys:
                self.storage.delete(key)
            raise

        # Dispatch Celery tasks strictly AFTER DB commit so workers see committed rows.
        updated_task_ids = False
        for doc, job in created_pairs:
            task_id = self.task_dispatcher(doc.id, job.id)
            if task_id:
                job.celery_task_id = task_id
                updated_task_ids = True

        if updated_task_ids:
            await self.session.commit()
            for doc, _ in created_pairs:
                await self.session.refresh(doc)

        return DocumentUploadResponse(
            documents=[DocumentResponse.model_validate(doc) for doc, _ in created_pairs],
            errors=errors,
        )

    async def list_documents(
        self,
        *,
        current_user: User,
        q: str | None = None,
        processing_status: str | None = None,
        category: str | None = None,
        file_extension: str | None = None,
        collection_id: uuid.UUID | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        limit: int = 20,
        offset: int = 0,
    ) -> DocumentListResponse:
        if collection_id is not None:
            await self.repo.verify_collection_ownership(
                collection_id=collection_id,
                user_id=current_user.id,
            )

        items, total = await self.repo.list_for_user(
            user_id=current_user.id,
            q=q,
            processing_status=processing_status,
            category=category,
            file_extension=file_extension,
            collection_id=collection_id,
            sort_by=sort_by,
            sort_order=sort_order,
            limit=limit,
            offset=offset,
        )
        return DocumentListResponse(
            items=[DocumentResponse.model_validate(doc) for doc in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def get_document(
        self,
        *,
        current_user: User,
        document_id: uuid.UUID,
    ) -> DocumentResponse:
        document = await self.repo.get_by_id_for_user(
            document_id=document_id,
            user_id=current_user.id,
        )
        if document is None:
            raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
        return DocumentResponse.model_validate(document)

    async def get_document_status(
        self,
        *,
        current_user: User,
        document_id: uuid.UUID,
    ) -> DocumentStatusResponse:
        document = await self.repo.get_by_id_for_user(
            document_id=document_id,
            user_id=current_user.id,
        )
        if document is None:
            raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
        latest_job = await self.jobs.get_latest_for_document(
            document_id=document.id,
            user_id=current_user.id,
        )
        return DocumentStatusResponse(
            document_id=document.id,
            processing_status=document.processing_status,
            processing_error=document.processing_error,
            page_count=document.page_count,
            word_count=document.word_count,
            chunk_count=document.chunk_count,
            latest_job=(
                ProcessingJobResponse.model_validate(latest_job) if latest_job else None
            ),
        )

    async def list_document_chunks(
        self,
        *,
        current_user: User,
        document_id: uuid.UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> DocumentChunkListResponse:
        document = await self.repo.get_by_id_for_user(
            document_id=document_id,
            user_id=current_user.id,
        )
        if document is None:
            raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")

        items, total = await self.jobs.list_chunks_for_document(
            document_id=document.id,
            user_id=current_user.id,
            limit=limit,
            offset=offset,
        )
        return DocumentChunkListResponse(
            items=[DocumentChunkResponse.model_validate(item) for item in items],
            total=total,
            limit=limit,
            offset=offset,
        )

    async def reprocess_document(
        self,
        *,
        current_user: User,
        document_id: uuid.UUID,
        client_meta: ClientMetadata,
    ) -> ProcessingJobResponse:
        document = await self.repo.get_by_id_for_user(
            document_id=document_id,
            user_id=current_user.id,
        )
        if document is None:
            raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")

        latest_job = await self.jobs.get_latest_for_document(
            document_id=document.id,
            user_id=current_user.id,
        )
        if latest_job is not None and latest_job.status == "running":
            raise ConflictError(
                "Document is currently being processed.",
                code="DOCUMENT_ALREADY_PROCESSING",
            )

        document.processing_status = "pending"
        document.processing_error = None
        new_job = await self.jobs.create_job(
            user_id=current_user.id,
            document_id=document.id,
            job_type="reprocess",
        )
        await self.audit.record(
            user_id=current_user.id,
            action="document.reprocess",
            status="success",
            resource_type="document",
            resource_id=document.id,
            client_meta=client_meta,
            details={"job_id": str(new_job.id)},
        )
        await self.session.commit()
        await self.session.refresh(new_job)

        task_id = self.task_dispatcher(document.id, new_job.id)
        if task_id:
            new_job.celery_task_id = task_id
            await self.session.commit()
            await self.session.refresh(new_job)

        return ProcessingJobResponse.model_validate(new_job)

    async def update_document(
        self,
        *,
        current_user: User,
        document_id: uuid.UUID,
        payload: DocumentUpdateRequest,
        client_meta: ClientMetadata,
    ) -> DocumentResponse:
        document = await self.repo.get_by_id_for_user(
            document_id=document_id,
            user_id=current_user.id,
        )
        if document is None:
            raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")

        updated = await self.repo.update_document(
            document,
            title=payload.title,
            category=payload.category,
            tags=payload.tags,
        )
        await self.audit.record(
            user_id=current_user.id,
            action="document.update",
            status="success",
            resource_type="document",
            resource_id=document.id,
            client_meta=client_meta,
            details={"title": updated.title},
        )
        await self.session.commit()
        await self.session.refresh(updated)
        return DocumentResponse.model_validate(updated)

    async def prepare_download(
        self,
        *,
        current_user: User,
        document_id: uuid.UUID,
        client_meta: ClientMetadata,
    ) -> tuple[Document, Iterator[bytes], str]:
        document = await self.repo.get_by_id_for_user(
            document_id=document_id,
            user_id=current_user.id,
        )
        if document is None:
            raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")

        stream = self.storage.iter_chunks(document.storage_path)
        await self.audit.record(
            user_id=current_user.id,
            action="document.download",
            status="success",
            resource_type="document",
            resource_id=document.id,
            client_meta=client_meta,
        )
        await self.session.commit()

        safe_name = sanitize_download_filename(document.original_filename)
        return document, stream, safe_name

    async def delete_document(
        self,
        *,
        current_user: User,
        document_id: uuid.UUID,
        client_meta: ClientMetadata,
    ) -> None:
        document = await self.repo.get_by_id_for_user(
            document_id=document_id,
            user_id=current_user.id,
        )
        if document is None:
            raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")

        storage_path = document.storage_path
        filename = document.original_filename
        await self.repo.delete_document(document)
        await self.audit.record(
            user_id=current_user.id,
            action="document.delete",
            status="success",
            resource_type="document",
            resource_id=document_id,
            client_meta=client_meta,
            details={"filename": filename},
        )
        await self.session.commit()
        self.storage.delete(storage_path)
