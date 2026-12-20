"""Pydantic schemas for document upload, listing, details, and updates."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    original_filename: str
    file_extension: str
    mime_type: str
    file_size_bytes: int
    sha256_checksum: str
    page_count: int | None
    word_count: int | None
    chunk_count: int
    processing_status: str
    processing_error: str | None
    category: str | None
    category_source: str | None = None
    tags: list[str]
    summary: str | None
    detailed_summary: str | None = None
    structured_summary: dict[str, Any] | None = None
    summary_updated_at: datetime | None
    extracted_text_preview: str | None
    created_at: datetime
    updated_at: datetime


class DocumentUploadError(BaseModel):
    filename: str
    code: str
    message: str


class DocumentUploadResponse(BaseModel):
    documents: list[DocumentResponse]
    errors: list[DocumentUploadError] = Field(default_factory=list)


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    total: int
    limit: int
    offset: int


class DocumentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    category: str | None = Field(default=None, max_length=64)
    tags: list[str] | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Document title cannot be empty.")
        return cleaned

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        cleaned: list[str] = []
        seen: set[str] = set()
        for tag in value:
            norm = tag.strip()
            if norm and norm.lower() not in seen:
                seen.add(norm.lower())
                cleaned.append(norm[:40])
        return cleaned[:20]
