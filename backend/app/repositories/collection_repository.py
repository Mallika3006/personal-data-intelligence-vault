"""Repository for user-scoped document collections and membership links."""

import uuid

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat import Conversation
from app.models.collection import Collection, CollectionDocument
from app.models.document import Document


class CollectionRepository:
    """Data access layer for user-owned collections."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id_for_user(
        self,
        *,
        collection_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Collection | None:
        stmt = select(Collection).where(
            Collection.id == collection_id,
            Collection.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_name_for_user(
        self,
        *,
        name: str,
        user_id: uuid.UUID,
    ) -> Collection | None:
        stmt = select(Collection).where(
            Collection.user_id == user_id,
            func.lower(Collection.name) == name.strip().lower(),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        name: str,
        description: str | None,
        color: str | None,
    ) -> Collection:
        col = Collection(
            user_id=user_id,
            name=name.strip(),
            description=description.strip() if description else None,
            color=color,
        )
        self.session.add(col)
        await self.session.flush()
        return col

    async def list_with_stats(
        self,
        *,
        user_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[tuple[Collection, int, int]], int]:
        total = int(
            (
                await self.session.execute(
                    select(func.count())
                    .select_from(Collection)
                    .where(Collection.user_id == user_id)
                )
            ).scalar_one()
        )

        stmt = (
            select(
                Collection,
                func.count(Document.id).label("document_count"),
                func.coalesce(func.sum(Document.file_size_bytes), 0).label("total_size_bytes"),
            )
            .outerjoin(CollectionDocument, CollectionDocument.collection_id == Collection.id)
            .outerjoin(
                Document,
                (Document.id == CollectionDocument.document_id) & (Document.user_id == user_id),
            )
            .where(Collection.user_id == user_id)
            .group_by(Collection.id)
            .order_by(Collection.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        rows = (await self.session.execute(stmt)).all()
        return [(row[0], int(row[1]), int(row[2])) for row in rows], total

    async def list_member_documents(
        self,
        *,
        collection_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> list[Document]:
        stmt = (
            select(Document)
            .join(CollectionDocument, CollectionDocument.document_id == Document.id)
            .where(
                CollectionDocument.collection_id == collection_id,
                Document.user_id == user_id,
            )
            .order_by(CollectionDocument.added_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get_owned_documents_by_ids(
        self,
        *,
        document_ids: list[uuid.UUID],
        user_id: uuid.UUID,
    ) -> list[Document]:
        if not document_ids:
            return []
        stmt = select(Document).where(
            Document.user_id == user_id,
            Document.id.in_(document_ids),
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def add_documents(
        self,
        *,
        collection_id: uuid.UUID,
        document_ids: list[uuid.UUID],
    ) -> int:
        existing_stmt = select(CollectionDocument.document_id).where(
            CollectionDocument.collection_id == collection_id,
            CollectionDocument.document_id.in_(document_ids),
        )
        existing_ids = set((await self.session.execute(existing_stmt)).scalars().all())
        added = 0
        for doc_id in dict.fromkeys(document_ids):
            if doc_id not in existing_ids:
                self.session.add(
                    CollectionDocument(collection_id=collection_id, document_id=doc_id)
                )
                added += 1
        await self.session.flush()
        return added

    async def remove_document(
        self,
        *,
        collection_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> bool:
        stmt = delete(CollectionDocument).where(
            CollectionDocument.collection_id == collection_id,
            CollectionDocument.document_id == document_id,
        )
        result = await self.session.execute(stmt)
        return bool((result.rowcount or 0) > 0)

    async def detach_conversations_for_collection(
        self,
        *,
        collection_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> None:
        stmt = (
            update(Conversation)
            .where(
                Conversation.collection_id == collection_id,
                Conversation.user_id == user_id,
            )
            .values(scope_type="detached", collection_id=None)
        )
        await self.session.execute(stmt)

    async def delete_collection(self, collection: Collection) -> None:
        await self.session.delete(collection)
        await self.session.flush()
