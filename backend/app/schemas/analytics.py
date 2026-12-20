"""Pydantic schemas for real PostgreSQL vault analytics endpoints."""

import uuid
from datetime import date

from pydantic import BaseModel


class LabelCountItem(BaseModel):
    label: str
    count: int


class AnalyticsOverviewResponse(BaseModel):
    total_documents: int
    total_storage_bytes: int
    total_chunks: int
    total_words: int
    total_collections: int
    total_conversations: int
    total_ai_queries: int
    completed_documents: int
    processing_documents: int
    failed_documents: int
    status_breakdown: list[LabelCountItem]
    extension_breakdown: list[LabelCountItem]
    category_breakdown: list[LabelCountItem]


class DailyActivityPoint(BaseModel):
    date: date
    uploads: int
    ai_queries: int
    failed_jobs: int


class AnalyticsActivityResponse(BaseModel):
    days: int
    series: list[DailyActivityPoint]


class TopCitedDocumentItem(BaseModel):
    document_id: uuid.UUID
    document_title: str
    file_extension: str
    category: str | None
    citation_count: int


class TopDocumentsResponse(BaseModel):
    items: list[TopCitedDocumentItem]
