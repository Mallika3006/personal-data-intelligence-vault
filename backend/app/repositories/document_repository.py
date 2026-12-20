"""Repository for user-isolated Document and ProcessingJob persistence."""

import uuid

from sqlalchemy import asc, desc, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.chat import Conversation
from app.models.collection import Collection, CollectionDocument
from app.models.document import Document
from app.models.job import ProcessingJob

_SORT_COLUMNS = {
    "created_at": Document.created_at,
    "updated_at": Document.updated_at,
    "title": Document.title,
    "file_size_bytes": Document.file_size_bytes,
}


class DocumentRepository:
    """Data access layer for user-owned documents."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def verify_collection_ownership(
        self,
        *,
        collection_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Collection:
        stmt = select(Collection).where(
            Collection.id == collection_id,
            Collection.user_id == user_id,
        )
        collection = (await self.session.execute(stmt)).scalar_one_or_none()
        if collection is None:
            raise NotFoundError("Collection not found.", code="COLLECTION_NOT_FOUND")
        return collection

    async def create_document_with_job(
        self,
        *,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        title: str,
        original_filename: str,
        file_extension: str,
        mime_type: str,
        file_size_bytes: int,
        sha256_checksum: str,
        storage_path: str,
        collection_id: uuid.UUID | None = None,
    ) -> tuple[Document, ProcessingJob]:
        document = Document(
            id=document_id,
            user_id=user_id,
            title=title,
            original_filename=original_filename,
            file_extension=file_extension,
            mime_type=mime_type,
            file_size_bytes=file_size_bytes,
            sha256_checksum=sha256_checksum,
            storage_path=storage_path,
            processing_status="pending",
        )
        self.session.add(document)

        job = ProcessingJob(
            user_id=user_id,
            document_id=document_id,
            job_type="ingest",
            status="queued",
            current_stage="queued",
            progress_pct=0,
        )
        self.session.add(job)

        if collection_id is not None:
            await self.verify_collection_ownership(collection_id=collection_id, user_id=user_id)
            self.session.add(
                CollectionDocument(collection_id=collection_id, document_id=document_id)
            )

        await self.session.flush()
        return document, job

    async def get_by_id_for_user(
        self,
        *,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Document | None:
        stmt = select(Document).where(
            Document.id == document_id,
            Document.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_for_user(
        self,
        *,
        user_id: uuid.UUID,
        q: str | None = None,
        processing_status: str | None = None,
        category: str | None = None,
        file_extension: str | None = None,
        collection_id: uuid.UUID | None = None,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[Document], int]:
        filters = [Document.user_id == user_id]

        if q:
            pattern = f"%{q.strip()}%"
            filters.append(
                or_(
                    Document.title.ilike(pattern),
                    Document.original_filename.ilike(pattern),
                )
            )
        if processing_status:
            filters.append(Document.processing_status == processing_status)
        if category:
            filters.append(Document.category == category)
        if file_extension:
            filters.append(Document.file_extension == file_extension.lstrip(".").lower())

        base_stmt = select(Document).where(*filters)
        count_stmt = select(func.count()).select_from(Document).where(*filters)

        if collection_id is not None:
            base_stmt = base_stmt.join(
                CollectionDocument,
                CollectionDocument.document_id == Document.id,
            ).where(CollectionDocument.collection_id == collection_id)
            count_stmt = count_stmt.join(
                CollectionDocument,
                CollectionDocument.document_id == Document.id,
            ).where(CollectionDocument.collection_id == collection_id)

        total = int((await self.session.execute(count_stmt)).scalar_one())

        sort_col = _SORT_COLUMNS.get(sort_by, Document.created_at)
        order_expr = asc(sort_col) if sort_order == "asc" else desc(sort_col)

        items_stmt = base_stmt.order_by(order_expr).limit(limit).offset(offset)
        items = list((await self.session.execute(items_stmt)).scalars().all())
        return items, total

    async def update_document(
        self,
        document: Document,
        *,
        title: str | None = None,
        category: str | None = None,
        category_source: str | None = None,
        tags: list[str] | None = None,
    ) -> Document:
        if title is not None:
            document.title = title
        if category is not None:
            document.category = category
            document.category_source = category_source or "user"
        if tags is not None:
            document.tags = tags
        await self.session.flush()
        await self.session.refresh(document)
        return document

    async def delete_document(self, document: Document) -> None:
        await self.session.execute(
            update(Conversation)
            .where(
                Conversation.document_id == document.id,
                Conversation.user_id == document.user_id,
            )
            .values(scope_type="detached", document_id=None)
        )
        await self.session.delete(document)
        await self.session.flush()
