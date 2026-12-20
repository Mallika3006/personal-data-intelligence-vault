"""Persistent AI conversation & multi-turn RAG chat service."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingService
from app.ai.llm import ChatLLM
from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.models.chat import Conversation
from app.models.user import User
from app.rag.context import ConversationTurn
from app.rag.qa_engine import RAGEngine
from app.repositories.chat_repository import ChatRepository
from app.repositories.collection_repository import CollectionRepository
from app.repositories.document_repository import DocumentRepository
from app.schemas.chat import (
    ChatAskRequest,
    ChatTurnResponse,
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationListResponse,
    ConversationResponse,
    ConversationUpdateRequest,
    MessageResponse,
    MessageSourceResponse,
    SendMessageRequest,
)
from app.security.dependencies import ClientMetadata
from app.services.audit_service import AuditService

_DEFAULT_CONVERSATION_TITLE = "New Conversation"


def _derive_title_from_question(question: str) -> str:
    cleaned = " ".join(question.split())
    if len(cleaned) <= 72:
        return cleaned
    return f"{cleaned[:69].rstrip()}..."


class ChatService:
    """Manages persistent scoped AI conversations and grounded multi-turn follow-ups."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        embedding_service: EmbeddingService | None = None,
        llm_client: ChatLLM | None = None,
    ) -> None:
        self.session = session
        self.repo = ChatRepository(session)
        self.docs = DocumentRepository(session)
        self.collections = CollectionRepository(session)
        self.audit = AuditService(session)
        self.engine = RAGEngine(
            session=session,
            settings=settings,
            embedding_service=embedding_service,
            llm_client=llm_client,
        )

    async def _validate_scope_ownership(
        self,
        *,
        user_id: uuid.UUID,
        scope_type: str,
        document_id: uuid.UUID | None,
        collection_id: uuid.UUID | None,
        document_ids: list[uuid.UUID] | None,
    ) -> None:
        if scope_type == "document" and document_id is not None:
            doc = await self.docs.get_by_id_for_user(document_id=document_id, user_id=user_id)
            if doc is None:
                raise NotFoundError("Document not found.", code="DOCUMENT_NOT_FOUND")
        elif scope_type == "collection" and collection_id is not None:
            col = await self.collections.get_by_id_for_user(
                collection_id=collection_id,
                user_id=user_id,
            )
            if col is None:
                raise NotFoundError("Collection not found.", code="COLLECTION_NOT_FOUND")
        elif scope_type == "documents" and document_ids:
            unique_ids = list(dict.fromkeys(document_ids))
            owned = await self.collections.get_owned_documents_by_ids(
                document_ids=unique_ids,
                user_id=user_id,
            )
            if len(owned) != len(unique_ids):
                raise NotFoundError(
                    "One or more target documents were not found.",
                    code="DOCUMENT_NOT_FOUND",
                )

    def _to_message_response(self, msg) -> MessageResponse:
        sources = [
            MessageSourceResponse.model_validate(src)
            for src in sorted(msg.sources, key=lambda s: s.citation_index)
        ]
        return MessageResponse(
            id=msg.id,
            conversation_id=msg.conversation_id,
            role=msg.role,
            content=msg.content,
            model_name=msg.model_name,
            prompt_tokens=msg.prompt_tokens,
            completion_tokens=msg.completion_tokens,
            latency_ms=msg.latency_ms,
            insufficient_evidence=msg.insufficient_evidence,
            sources=sources,
            created_at=msg.created_at,
        )

    async def create_conversation(
        self,
        *,
        current_user: User,
        payload: ConversationCreateRequest,
        client_meta: ClientMetadata,
    ) -> ConversationResponse:
        await self._validate_scope_ownership(
            user_id=current_user.id,
            scope_type=payload.scope_type,
            document_id=payload.document_id,
            collection_id=payload.collection_id,
            document_ids=payload.document_ids,
        )
        title = (
            payload.title.strip()
            if payload.title and payload.title.strip()
            else _DEFAULT_CONVERSATION_TITLE
        )
        conv = await self.repo.create_conversation(
            user_id=current_user.id,
            title=title,
            scope_type=payload.scope_type,
            document_id=payload.document_id,
            collection_id=payload.collection_id,
            scoped_document_ids=payload.document_ids,
        )
        await self.audit.record(
            user_id=current_user.id,
            action="conversation.create",
            status="success",
            resource_type="conversation",
            resource_id=conv.id,
            client_meta=client_meta,
            details={"scope_type": conv.scope_type},
        )
        await self.session.commit()
        await self.session.refresh(conv)
        return ConversationResponse(
            id=conv.id,
            title=conv.title,
            scope_type=conv.scope_type,
            document_id=conv.document_id,
            collection_id=conv.collection_id,
            scoped_document_ids=conv.scoped_document_ids,
            message_count=0,
            last_message_preview=None,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )

    async def list_conversations(
        self,
        *,
        current_user: User,
        scope_type: str | None = None,
        q: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> ConversationListResponse:
        rows, total = await self.repo.list_conversations_for_user(
            user_id=current_user.id,
            scope_type=scope_type,
            q=q,
            limit=limit,
            offset=offset,
        )
        items = [
            ConversationResponse(
                id=conv.id,
                title=conv.title,
                scope_type=conv.scope_type,
                document_id=conv.document_id,
                collection_id=conv.collection_id,
                scoped_document_ids=conv.scoped_document_ids,
                message_count=msg_count,
                last_message_preview=preview,
                created_at=conv.created_at,
                updated_at=conv.updated_at,
            )
            for conv, msg_count, preview in rows
        ]
        return ConversationListResponse(items=items, total=total, limit=limit, offset=offset)

    async def get_conversation_detail(
        self,
        *,
        current_user: User,
        conversation_id: uuid.UUID,
    ) -> ConversationDetailResponse:
        conv = await self.repo.get_conversation_for_user(
            conversation_id=conversation_id,
            user_id=current_user.id,
        )
        if conv is None:
            raise NotFoundError("Conversation not found.", code="CONVERSATION_NOT_FOUND")

        messages = await self.repo.list_messages_with_sources(
            conversation_id=conv.id,
            user_id=current_user.id,
        )
        return ConversationDetailResponse(
            id=conv.id,
            title=conv.title,
            scope_type=conv.scope_type,
            document_id=conv.document_id,
            collection_id=conv.collection_id,
            scoped_document_ids=conv.scoped_document_ids,
            message_count=len(messages),
            last_message_preview=messages[-1].content[:160] if messages else None,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            messages=[self._to_message_response(m) for m in messages],
        )

    async def rename_conversation(
        self,
        *,
        current_user: User,
        conversation_id: uuid.UUID,
        payload: ConversationUpdateRequest,
        client_meta: ClientMetadata,
    ) -> ConversationResponse:
        conv = await self.repo.get_conversation_for_user(
            conversation_id=conversation_id,
            user_id=current_user.id,
        )
        if conv is None:
            raise NotFoundError("Conversation not found.", code="CONVERSATION_NOT_FOUND")

        conv.title = payload.title
        await self.audit.record(
            user_id=current_user.id,
            action="conversation.rename",
            status="success",
            resource_type="conversation",
            resource_id=conv.id,
            client_meta=client_meta,
            details={"title": conv.title},
        )
        await self.session.commit()
        await self.session.refresh(conv)
        messages = await self.repo.list_messages_with_sources(
            conversation_id=conv.id,
            user_id=current_user.id,
        )
        return ConversationResponse(
            id=conv.id,
            title=conv.title,
            scope_type=conv.scope_type,
            document_id=conv.document_id,
            collection_id=conv.collection_id,
            scoped_document_ids=conv.scoped_document_ids,
            message_count=len(messages),
            last_message_preview=messages[-1].content[:160] if messages else None,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )

    async def delete_conversation(
        self,
        *,
        current_user: User,
        conversation_id: uuid.UUID,
        client_meta: ClientMetadata,
    ) -> None:
        conv = await self.repo.get_conversation_for_user(
            conversation_id=conversation_id,
            user_id=current_user.id,
        )
        if conv is None:
            raise NotFoundError("Conversation not found.", code="CONVERSATION_NOT_FOUND")

        await self.repo.delete_conversation(conv)
        await self.audit.record(
            user_id=current_user.id,
            action="conversation.delete",
            status="success",
            resource_type="conversation",
            resource_id=conversation_id,
            client_meta=client_meta,
        )
        await self.session.commit()

    def _resolve_rag_scope(
        self, conv: Conversation
    ) -> tuple[list[uuid.UUID] | None, uuid.UUID | None]:
        if conv.scope_type == "detached":
            raise ConflictError(
                "The scoped document or collection for this conversation was deleted.",
                code="CONVERSATION_SCOPE_DETACHED",
            )
        if conv.scope_type == "document" and conv.document_id is not None:
            return [conv.document_id], None
        if conv.scope_type == "collection" and conv.collection_id is not None:
            return None, conv.collection_id
        if conv.scope_type == "documents" and conv.scoped_document_ids:
            return [uuid.UUID(did) for did in conv.scoped_document_ids], None
        return None, None

    async def send_message(
        self,
        *,
        current_user: User,
        conversation_id: uuid.UUID,
        payload: SendMessageRequest,
        client_meta: ClientMetadata,
    ) -> ChatTurnResponse:
        conv = await self.repo.get_conversation_for_user(
            conversation_id=conversation_id,
            user_id=current_user.id,
        )
        if conv is None:
            raise NotFoundError("Conversation not found.", code="CONVERSATION_NOT_FOUND")

        doc_ids, collection_id = self._resolve_rag_scope(conv)
        prior_messages = await self.repo.list_messages_with_sources(
            conversation_id=conv.id,
            user_id=current_user.id,
        )
        history_turns = [
            ConversationTurn(role=m.role, content=m.content)
            for m in prior_messages[-8:]
            if m.role in {"user", "assistant"}
        ]

        rag_result = await self.engine.answer_question(
            user_id=current_user.id,
            question=payload.question,
            history=history_turns,
            document_ids=doc_ids,
            collection_id=collection_id,
            top_k=payload.top_k,
        )

        if conv.title == _DEFAULT_CONVERSATION_TITLE and not prior_messages:
            conv.title = _derive_title_from_question(payload.question)

        user_msg, assistant_msg = await self.repo.add_turn_messages(
            conversation=conv,
            user_id=current_user.id,
            question=payload.question,
            answer=rag_result.answer,
            model_name=rag_result.model_name,
            prompt_tokens=rag_result.prompt_tokens,
            completion_tokens=rag_result.completion_tokens,
            latency_ms=rag_result.latency_ms,
            insufficient_evidence=rag_result.insufficient_evidence,
            citations=rag_result.citations,
        )
        await self.audit.record(
            user_id=current_user.id,
            action="chat.message",
            status="success",
            resource_type="conversation",
            resource_id=conv.id,
            client_meta=client_meta,
            details={
                "scope_type": conv.scope_type,
                "insufficient_evidence": rag_result.insufficient_evidence,
                "citation_count": len(rag_result.citations),
                "latency_ms": rag_result.latency_ms,
            },
        )
        await self.session.commit()
        await self.session.refresh(conv)

        total_msgs = len(prior_messages) + 2
        return ChatTurnResponse(
            conversation=ConversationResponse(
                id=conv.id,
                title=conv.title,
                scope_type=conv.scope_type,
                document_id=conv.document_id,
                collection_id=conv.collection_id,
                scoped_document_ids=conv.scoped_document_ids,
                message_count=total_msgs,
                last_message_preview=assistant_msg.content[:160],
                created_at=conv.created_at,
                updated_at=conv.updated_at,
            ),
            user_message=self._to_message_response(user_msg),
            assistant_message=self._to_message_response(assistant_msg),
        )

    async def ask(
        self,
        *,
        current_user: User,
        payload: ChatAskRequest,
        client_meta: ClientMetadata,
    ) -> ChatTurnResponse:
        if payload.conversation_id is not None:
            return await self.send_message(
                current_user=current_user,
                conversation_id=payload.conversation_id,
                payload=SendMessageRequest(question=payload.question, top_k=payload.top_k),
                client_meta=client_meta,
            )

        create_req = ConversationCreateRequest(
            title=payload.title or _derive_title_from_question(payload.question),
            scope_type=payload.scope_type,
            document_id=payload.document_id,
            collection_id=payload.collection_id,
            document_ids=payload.document_ids,
        )
        created = await self.create_conversation(
            current_user=current_user,
            payload=create_req,
            client_meta=client_meta,
        )
        return await self.send_message(
            current_user=current_user,
            conversation_id=created.id,
            payload=SendMessageRequest(question=payload.question, top_k=payload.top_k),
            client_meta=client_meta,
        )
