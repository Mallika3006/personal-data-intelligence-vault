"""Pydantic schemas for persistent AI conversations, messages, and source citations."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ConversationCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    scope_type: Literal["all", "document", "collection", "documents"] = "all"
    document_id: uuid.UUID | None = None
    collection_id: uuid.UUID | None = None
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def validate_scope(self) -> "ConversationCreateRequest":
        if self.scope_type == "all":
            if self.document_id or self.collection_id or self.document_ids:
                raise ValueError(
                    "scope_type='all' cannot specify document_id, collection_id, or document_ids."
                )
        elif self.scope_type == "document":
            if not self.document_id or self.collection_id or self.document_ids:
                raise ValueError("scope_type='document' requires only document_id.")
        elif self.scope_type == "collection":
            if not self.collection_id or self.document_id or self.document_ids:
                raise ValueError("scope_type='collection' requires only collection_id.")
        elif self.scope_type == "documents" and (
            not self.document_ids or self.document_id or self.collection_id
        ):
            raise ValueError("scope_type='documents' requires non-empty document_ids.")
        return self


class ConversationUpdateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Conversation title cannot be empty.")
        return cleaned


class SendMessageRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=12)

    @field_validator("question")
    @classmethod
    def clean_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be blank.")
        return cleaned


class ChatAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=255)
    scope_type: Literal["all", "document", "collection", "documents"] = "all"
    document_id: uuid.UUID | None = None
    collection_id: uuid.UUID | None = None
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    top_k: int | None = Field(default=None, ge=1, le=12)

    @field_validator("question")
    @classmethod
    def clean_question(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Question cannot be blank.")
        return cleaned


class MessageSourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID | None
    chunk_id: uuid.UUID | None
    citation_index: int
    document_title: str
    page_number: int | None
    page_end: int | None
    snippet: str
    vector_score: float | None
    keyword_score: float | None
    rerank_score: float | None
    created_at: datetime


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    conversation_id: uuid.UUID
    role: str
    content: str
    model_name: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: int | None
    insufficient_evidence: bool
    sources: list[MessageSourceResponse] = Field(default_factory=list)
    created_at: datetime


class ConversationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    scope_type: str
    document_id: uuid.UUID | None
    collection_id: uuid.UUID | None
    scoped_document_ids: list[str] = Field(default_factory=list)
    message_count: int = 0
    last_message_preview: str | None = None
    created_at: datetime
    updated_at: datetime


class ConversationDetailResponse(ConversationResponse):
    messages: list[MessageResponse] = Field(default_factory=list)


class ConversationListResponse(BaseModel):
    items: list[ConversationResponse]
    total: int
    limit: int
    offset: int


class ChatTurnResponse(BaseModel):
    conversation: ConversationResponse
    user_message: MessageResponse
    assistant_message: MessageResponse
