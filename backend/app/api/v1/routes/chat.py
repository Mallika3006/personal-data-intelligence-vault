"""Authenticated persistent AI conversations and multi-turn chat routes."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, status

from app.ai.embeddings import EmbeddingService
from app.ai.llm import ChatLLM
from app.api.deps import AppSettings, CurrentUser, DbSession, RequestClientMeta
from app.schemas.chat import (
    ChatAskRequest,
    ChatTurnResponse,
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationResponse,
    ConversationUpdateRequest,
    SendMessageRequest,
)
from app.services.chat_service import ChatService

router = APIRouter(tags=["AI Chat & Conversations"])


def get_chat_embedding_service() -> EmbeddingService | None:
    """Dependency hook allowing tests to inject a custom embedder."""
    return None


def get_chat_llm_client() -> ChatLLM | None:
    """Dependency hook allowing tests to inject a deterministic ChatLLM double."""
    return None


def get_chat_service(
    session: DbSession,
    settings: AppSettings,
    embedding_service: EmbeddingService | None = Depends(get_chat_embedding_service),
    llm_client: ChatLLM | None = Depends(get_chat_llm_client),
) -> ChatService:
    return ChatService(
        session=session,
        settings=settings,
        embedding_service=embedding_service,
        llm_client=llm_client,
    )


@router.post(
    "/conversations",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    payload: ConversationCreateRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: ChatService = Depends(get_chat_service),
) -> ConversationResponse:
    """Create a persistent conversation scoped to all, one document, collection, or document set."""
    return await service.create_conversation(
        current_user=current_user,
        payload=payload,
        client_meta=client_meta,
    )


@router.get(
    "/conversations",
    response_model=ConversationListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_conversations(
    current_user: CurrentUser,
    scope_type: Literal["all", "document", "collection", "documents", "detached"] | None = Query(
        default=None
    ),
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: ChatService = Depends(get_chat_service),
) -> ConversationListResponse:
    """List persistent conversations owned by the authenticated user."""
    return await service.list_conversations(
        current_user=current_user,
        scope_type=scope_type,
        q=q,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def get_conversation(
    conversation_id: uuid.UUID,
    current_user: CurrentUser,
    service: ChatService = Depends(get_chat_service),
) -> ConversationDetailResponse:
    """Load full conversation history including ordered messages and source citations."""
    return await service.get_conversation_detail(
        current_user=current_user,
        conversation_id=conversation_id,
    )


@router.patch(
    "/conversations/{conversation_id}",
    response_model=ConversationResponse,
    status_code=status.HTTP_200_OK,
)
async def rename_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdateRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: ChatService = Depends(get_chat_service),
) -> ConversationResponse:
    """Rename a user-owned conversation."""
    return await service.rename_conversation(
        current_user=current_user,
        conversation_id=conversation_id,
        payload=payload,
        client_meta=client_meta,
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: uuid.UUID,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: ChatService = Depends(get_chat_service),
) -> None:
    """Delete a user-owned conversation and its message history."""
    await service.delete_conversation(
        current_user=current_user,
        conversation_id=conversation_id,
        client_meta=client_meta,
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ChatTurnResponse,
    status_code=status.HTTP_200_OK,
)
async def send_conversation_message(
    conversation_id: uuid.UUID,
    payload: SendMessageRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: ChatService = Depends(get_chat_service),
) -> ChatTurnResponse:
    """Send a question or follow-up inside a persistent scoped conversation."""
    return await service.send_message(
        current_user=current_user,
        conversation_id=conversation_id,
        payload=payload,
        client_meta=client_meta,
    )


@router.post(
    "/chat/ask",
    response_model=ChatTurnResponse,
    status_code=status.HTTP_200_OK,
)
async def chat_ask(
    payload: ChatAskRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: ChatService = Depends(get_chat_service),
) -> ChatTurnResponse:
    """Ask a grounded question, auto-creating a scoped conversation if needed."""
    return await service.ask(
        current_user=current_user,
        payload=payload,
        client_meta=client_meta,
    )
