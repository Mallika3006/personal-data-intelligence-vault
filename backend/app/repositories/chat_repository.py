"""Repository for user-isolated Conversations, Messages, and MessageSources."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.chat import Conversation, Message, MessageSource
from app.rag.qa_engine import RAGCitation


class ChatRepository:
    """Data access layer for persistent AI conversations and citations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_conversation(
        self,
        *,
        user_id: uuid.UUID,
        title: str,
        scope_type: str,
        document_id: uuid.UUID | None = None,
        collection_id: uuid.UUID | None = None,
        scoped_document_ids: list[uuid.UUID] | None = None,
    ) -> Conversation:
        conv = Conversation(
            user_id=user_id,
            title=title[:255],
            scope_type=scope_type,
            document_id=document_id,
            collection_id=collection_id,
            scoped_document_ids=[str(did) for did in (scoped_document_ids or [])],
        )
        self.session.add(conv)
        await self.session.flush()
        return conv

    async def get_conversation_for_user(
        self,
        *,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Conversation | None:
        stmt = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_conversations_for_user(
        self,
        *,
        user_id: uuid.UUID,
        scope_type: str | None = None,
        q: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[tuple[Conversation, int, str | None]], int]:
        filters = [Conversation.user_id == user_id]
        if scope_type:
            filters.append(Conversation.scope_type == scope_type)
        if q:
            filters.append(Conversation.title.ilike(f"%{q.strip()}%"))

        total = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(Conversation).where(*filters)
                )
            ).scalar_one()
        )

        stmt = (
            select(Conversation)
            .where(*filters)
            .order_by(Conversation.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        conversations = list((await self.session.execute(stmt)).scalars().all())
        if not conversations:
            return [], total

        conv_ids = [c.id for c in conversations]
        counts_rows = (
            await self.session.execute(
                select(Message.conversation_id, func.count(Message.id))
                .where(Message.conversation_id.in_(conv_ids))
                .group_by(Message.conversation_id)
            )
        ).all()
        counts_map = {row[0]: int(row[1]) for row in counts_rows}

        # Fetch latest message content per conversation for clean history previews.
        latest_subq = (
            select(
                Message.conversation_id,
                Message.content,
                func.row_number()
                .over(
                    partition_by=Message.conversation_id,
                    order_by=Message.created_at.desc(),
                )
                .label("rn"),
            )
            .where(Message.conversation_id.in_(conv_ids))
            .subquery()
        )
        preview_rows = (
            await self.session.execute(
                select(latest_subq.c.conversation_id, latest_subq.c.content).where(
                    latest_subq.c.rn == 1
                )
            )
        ).all()
        preview_map = {row[0]: str(row[1])[:160] for row in preview_rows}

        enriched = [
            (conv, counts_map.get(conv.id, 0), preview_map.get(conv.id))
            for conv in conversations
        ]
        return enriched, total

    async def list_messages_with_sources(
        self,
        *,
        conversation_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> list[Message]:
        role_order = case(
            (Message.role == "user", 0),
            (Message.role == "assistant", 1),
            else_=2,
        )
        stmt = (
            select(Message)
            .options(selectinload(Message.sources))
            .where(
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
            .order_by(Message.created_at.asc(), role_order.asc())
        )
        messages = list((await self.session.execute(stmt)).scalars().all())
        for msg in messages:
            msg.sources.sort(key=lambda s: s.citation_index)
        return messages

    async def add_turn_messages(
        self,
        *,
        conversation: Conversation,
        user_id: uuid.UUID,
        question: str,
        answer: str,
        model_name: str | None,
        prompt_tokens: int | None,
        completion_tokens: int | None,
        latency_ms: int | None,
        insufficient_evidence: bool,
        citations: list[RAGCitation],
    ) -> tuple[Message, Message]:
        now = datetime.now(UTC)
        user_msg = Message(
            conversation_id=conversation.id,
            user_id=user_id,
            role="user",
            content=question,
            insufficient_evidence=False,
            created_at=now,
        )
        self.session.add(user_msg)
        await self.session.flush()

        assistant_msg = Message(
            conversation_id=conversation.id,
            user_id=user_id,
            role="assistant",
            content=answer,
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            insufficient_evidence=insufficient_evidence,
            created_at=now + timedelta(milliseconds=1),
        )
        self.session.add(assistant_msg)
        await self.session.flush()

        for cite in citations:
            self.session.add(
                MessageSource(
                    message_id=assistant_msg.id,
                    document_id=cite.document_id,
                    chunk_id=cite.chunk_id,
                    citation_index=cite.citation_index,
                    document_title=cite.document_title,
                    page_number=cite.page_number,
                    page_end=cite.page_end,
                    snippet=cite.snippet,
                    vector_score=cite.vector_score,
                    keyword_score=cite.keyword_score,
                    rerank_score=cite.rerank_score,
                )
            )

        conversation.updated_at = datetime.now(UTC)
        await self.session.flush()
        reloaded = list(
            (
                await self.session.execute(
                    select(Message)
                    .options(selectinload(Message.sources))
                    .where(Message.id.in_([user_msg.id, assistant_msg.id]))
                )
            )
            .scalars()
            .all()
        )
        msg_map = {m.id: m for m in reloaded}
        loaded_user = msg_map[user_msg.id]
        loaded_assistant = msg_map[assistant_msg.id]
        loaded_assistant.sources.sort(key=lambda s: s.citation_index)
        return loaded_user, loaded_assistant

    async def delete_conversation(self, conversation: Conversation) -> None:
        await self.session.delete(conversation)
        await self.session.flush()
