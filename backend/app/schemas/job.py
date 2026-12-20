"""Pydantic schemas for background processing jobs and extracted document chunks."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ProcessingJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    celery_task_id: str | None
    job_type: str
    status: str
    current_stage: str | None
    progress_pct: int
    attempt_count: int
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ProcessingJobListResponse(BaseModel):
    items: list[ProcessingJobResponse]
    total: int
    limit: int
    offset: int


class DocumentStatusResponse(BaseModel):
    document_id: uuid.UUID
    processing_status: str
    processing_error: str | None
    page_count: int | None
    word_count: int | None
    chunk_count: int
    latest_job: ProcessingJobResponse | None = None


class DocumentChunkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    chunk_index: int
    page_number: int | None
    page_end: int | None
    section_title: str | None
    content: str
    token_count: int
    char_count: int
    created_at: datetime


class DocumentChunkListResponse(BaseModel):
    items: list[DocumentChunkResponse]
    total: int
    limit: int
    offset: int
