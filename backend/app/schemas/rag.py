"""Pydantic schemas for grounded RAG question answering."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class RAGHistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class RAGQueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    history: list[RAGHistoryMessage] = Field(default_factory=list, max_length=12)
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    collection_id: uuid.UUID | None = None
    category: str | None = Field(default=None, max_length=64)
    top_k: int | None = Field(default=None, ge=1, le=12)

    @field_validator("question")
    @classmethod
    def clean_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be blank.")
        return cleaned


class RAGCitationResponse(BaseModel):
    citation_index: int
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    page_number: int | None
    page_end: int | None
    section_title: str | None
    snippet: str
    vector_score: float | None
    keyword_score: float | None
    rerank_score: float


class RAGQueryResponse(BaseModel):
    question: str
    answer: str
    insufficient_evidence: bool
    citations: list[RAGCitationResponse]
    model_name: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: int
    retrieved_chunks_count: int
    reranked_chunks_count: int
    injection_signals_detected: int
