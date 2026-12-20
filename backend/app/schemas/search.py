"""Pydantic schemas for semantic, keyword, and hybrid search requests and results."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class SemanticSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    mode: Literal["semantic", "hybrid", "keyword"] = "semantic"
    top_k: int = Field(default=10, ge=1, le=50)
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    collection_id: uuid.UUID | None = None
    category: str | None = Field(default=None, max_length=64)
    file_extension: Literal["pdf", "docx", "txt", "md"] | None = None
    page_number_min: int | None = Field(default=None, ge=1)
    page_number_max: int | None = Field(default=None, ge=1)
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_page_range(self) -> "SemanticSearchRequest":
        if not self.query.strip():
            raise ValueError("Search query cannot be blank.")
        if (
            self.page_number_min is not None
            and self.page_number_max is not None
            and self.page_number_min > self.page_number_max
        ):
            raise ValueError("page_number_min cannot be greater than page_number_max.")
        return self


class SearchResultItem(BaseModel):
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    file_extension: str
    category: str | None
    chunk_index: int
    page_number: int | None
    page_end: int | None
    section_title: str | None
    snippet: str
    content: str
    similarity_score: float
    vector_score: float | None = None
    keyword_score: float | None = None


class SemanticSearchResponse(BaseModel):
    query: str
    mode: Literal["semantic", "hybrid", "keyword"] = "semantic"
    total: int
    results: list[SearchResultItem]
