"""Pydantic schemas for user-defined categories, summaries, and auto-categorization."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class CategoryCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=500)
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Category name cannot be empty.")
        return cleaned


class CategoryUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=500)
    color: str | None = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Category name cannot be empty.")
        return cleaned


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    color: str | None
    document_count: int = 0
    created_at: datetime
    updated_at: datetime


class CategoryListResponse(BaseModel):
    items: list[CategoryResponse]
    default_categories: list[str]
    total: int


class StructuredSummarySchema(BaseModel):
    executive_summary: str
    key_points: list[str] = Field(default_factory=list)
    action_items: list[str] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)


class DocumentSummarizeRequest(BaseModel):
    summary_type: Literal["all", "short", "detailed", "structured"] = "all"


class DocumentSummaryResponse(BaseModel):
    document_id: uuid.UUID
    short_summary: str | None
    detailed_summary: str | None
    structured_summary: StructuredSummarySchema | None
    summary_updated_at: datetime | None
    model_name: str | None = None


class DocumentCategorizeResponse(BaseModel):
    document_id: uuid.UUID
    category: str
    category_source: str
    tags: list[str]
    model_name: str | None = None
