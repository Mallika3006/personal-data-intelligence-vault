"""Authenticated document management API routes."""

import uuid
from typing import Literal

from fastapi import APIRouter, Body, Depends, File, Form, Query, UploadFile, status
from fastapi.responses import StreamingResponse

from app.ai.llm import ChatLLM
from app.api.deps import AppSettings, CurrentUser, DbSession, RequestClientMeta
from app.schemas.category import (
    DocumentCategorizeResponse,
    DocumentSummarizeRequest,
    DocumentSummaryResponse,
)
from app.schemas.document import (
    DocumentListResponse,
    DocumentResponse,
    DocumentUpdateRequest,
    DocumentUploadResponse,
)
from app.schemas.job import (
    DocumentChunkListResponse,
    DocumentStatusResponse,
    ProcessingJobResponse,
)
from app.services.document_service import DocumentService, TaskDispatcher
from app.services.intelligence_service import IntelligenceService

router = APIRouter(prefix="/documents", tags=["Documents"])


def get_task_dispatcher() -> TaskDispatcher | None:
    """Dependency hook allowing tests to override Celery task dispatch."""
    return None


def get_intelligence_llm_client() -> ChatLLM | None:
    """Dependency hook allowing tests to inject a deterministic ChatLLM double."""
    return None


def get_document_service(
    session: DbSession,
    settings: AppSettings,
    task_dispatcher: TaskDispatcher | None = Depends(get_task_dispatcher),
) -> DocumentService:
    return DocumentService(
        session=session,
        settings=settings,
        task_dispatcher=task_dispatcher,
    )


def get_intelligence_service(
    session: DbSession,
    settings: AppSettings,
    llm_client: ChatLLM | None = Depends(get_intelligence_llm_client),
) -> IntelligenceService:
    return IntelligenceService(
        session=session,
        settings=settings,
        llm_client=llm_client,
    )


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def upload_documents(
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    files: list[UploadFile] | None = File(default=None),
    file: UploadFile | None = File(default=None),
    title: str | None = Form(default=None),
    collection_id: uuid.UUID | None = Form(default=None),
    service: DocumentService = Depends(get_document_service),
) -> DocumentUploadResponse:
    """Upload one or more PDF, DOCX, TXT, or Markdown documents securely."""
    uploads: list[UploadFile] = []
    if files:
        uploads.extend(files)
    if file is not None:
        uploads.append(file)

    return await service.upload_documents(
        current_user=current_user,
        uploads=uploads,
        title_override=title,
        collection_id=collection_id,
        client_meta=client_meta,
    )


@router.get("", response_model=DocumentListResponse, status_code=status.HTTP_200_OK)
async def list_documents(
    current_user: CurrentUser,
    q: str | None = Query(default=None, max_length=200),
    processing_status: Literal["pending", "processing", "completed", "failed"] | None = Query(
        default=None, alias="status"
    ),
    category: str | None = Query(default=None, max_length=64),
    file_extension: Literal["pdf", "docx", "txt", "md"] | None = Query(default=None),
    collection_id: uuid.UUID | None = Query(default=None),
    sort_by: Literal["created_at", "updated_at", "title", "file_size_bytes"] = Query(
        default="created_at"
    ),
    sort_order: Literal["asc", "desc"] = Query(default="desc"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: DocumentService = Depends(get_document_service),
) -> DocumentListResponse:
    """List documents owned by the authenticated user with search, filters, and sorting."""
    return await service.list_documents(
        current_user=current_user,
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


@router.get("/{document_id}", response_model=DocumentResponse, status_code=status.HTTP_200_OK)
async def get_document(
    document_id: uuid.UUID,
    current_user: CurrentUser,
    service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:
    """Retrieve metadata and processing status for a user-owned document."""
    return await service.get_document(current_user=current_user, document_id=document_id)


@router.get(
    "/{document_id}/status",
    response_model=DocumentStatusResponse,
    status_code=status.HTTP_200_OK,
)
async def get_document_status(
    document_id: uuid.UUID,
    current_user: CurrentUser,
    service: DocumentService = Depends(get_document_service),
) -> DocumentStatusResponse:
    """Retrieve lightweight document processing status and latest job telemetry."""
    return await service.get_document_status(current_user=current_user, document_id=document_id)


@router.get(
    "/{document_id}/chunks",
    response_model=DocumentChunkListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_document_chunks(
    document_id: uuid.UUID,
    current_user: CurrentUser,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: DocumentService = Depends(get_document_service),
) -> DocumentChunkListResponse:
    """Retrieve paginated extracted text chunks for a user-owned document."""
    return await service.list_document_chunks(
        current_user=current_user,
        document_id=document_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{document_id}/reprocess",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reprocess_document(
    document_id: uuid.UUID,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: DocumentService = Depends(get_document_service),
) -> ProcessingJobResponse:
    """Re-enqueue extraction and chunking for a user-owned document."""
    return await service.reprocess_document(
        current_user=current_user,
        document_id=document_id,
        client_meta=client_meta,
    )


@router.post(
    "/{document_id}/summarize",
    response_model=DocumentSummaryResponse,
    status_code=status.HTTP_200_OK,
)
async def summarize_document(
    document_id: uuid.UUID,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    payload: DocumentSummarizeRequest = Body(default_factory=DocumentSummarizeRequest),
    service: IntelligenceService = Depends(get_intelligence_service),
) -> DocumentSummaryResponse:
    """Generate short, detailed, and/or structured summaries for a processed document."""
    return await service.summarize_document(
        current_user=current_user,
        document_id=document_id,
        summary_type=payload.summary_type,
        client_meta=client_meta,
    )


@router.post(
    "/{document_id}/categorize",
    response_model=DocumentCategorizeResponse,
    status_code=status.HTTP_200_OK,
)
async def categorize_document(
    document_id: uuid.UUID,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: IntelligenceService = Depends(get_intelligence_service),
) -> DocumentCategorizeResponse:
    """Automatically classify a processed document and extract relevant tags."""
    return await service.categorize_document(
        current_user=current_user,
        document_id=document_id,
        client_meta=client_meta,
    )


@router.patch("/{document_id}", response_model=DocumentResponse, status_code=status.HTTP_200_OK)
async def update_document(
    document_id: uuid.UUID,
    payload: DocumentUpdateRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: DocumentService = Depends(get_document_service),
) -> DocumentResponse:
    """Rename or update category/tags for a user-owned document."""
    return await service.update_document(
        current_user=current_user,
        document_id=document_id,
        payload=payload,
        client_meta=client_meta,
    )


@router.get("/{document_id}/download", status_code=status.HTTP_200_OK)
async def download_document(
    document_id: uuid.UUID,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: DocumentService = Depends(get_document_service),
) -> StreamingResponse:
    """Stream original document bytes securely as an attachment."""
    document, stream, safe_name = await service.prepare_download(
        current_user=current_user,
        document_id=document_id,
        client_meta=client_meta,
    )
    return StreamingResponse(
        stream,
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
            "Content-Length": str(document.file_size_bytes),
        },
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: DocumentService = Depends(get_document_service),
) -> None:
    """Delete a user-owned document, its database records, and stored file."""
    await service.delete_document(
        current_user=current_user,
        document_id=document_id,
        client_meta=client_meta,
    )
