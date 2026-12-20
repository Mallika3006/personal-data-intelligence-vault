"""Repository for pgvector cosine similarity and PostgreSQL full-text search."""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.collection import CollectionDocument
from app.models.document import Document, DocumentChunk


@dataclass(frozen=True, slots=True)
class SearchChunkMatch:
    """Single vector or keyword search result row."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    file_extension: str
    category: str | None
    chunk_index: int
    page_number: int | None
    page_end: int | None
    section_title: str | None
    content: str
    score: float


# Backwards-compatible alias for Phase 6 imports
VectorSearchMatch = SearchChunkMatch


class SearchRepository:
    """Data access layer for user-isolated vector and keyword search queries."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def _build_common_filters(
        self,
        *,
        user_id: uuid.UUID,
        document_ids: list[uuid.UUID] | None,
        category: str | None,
        file_extension: str | None,
        page_number_min: int | None,
        page_number_max: int | None,
    ) -> list:
        filters = [
            DocumentChunk.user_id == user_id,
            Document.user_id == user_id,
            Document.processing_status == "completed",
        ]
        if document_ids:
            filters.append(DocumentChunk.document_id.in_(document_ids))
        if category:
            filters.append(Document.category == category)
        if file_extension:
            filters.append(Document.file_extension == file_extension.lstrip(".").lower())
        if page_number_min is not None:
            filters.append(DocumentChunk.page_number >= page_number_min)
        if page_number_max is not None:
            filters.append(DocumentChunk.page_number <= page_number_max)
        return filters

    async def semantic_search(
        self,
        *,
        user_id: uuid.UUID,
        query_embedding: list[float],
        top_k: int = 10,
        document_ids: list[uuid.UUID] | None = None,
        collection_id: uuid.UUID | None = None,
        category: str | None = None,
        file_extension: str | None = None,
        page_number_min: int | None = None,
        page_number_max: int | None = None,
        min_score: float = 0.0,
    ) -> list[SearchChunkMatch]:
        """Run pgvector HNSW cosine similarity search scoped strictly to user_id."""
        await self.session.execute(text("SET LOCAL hnsw.ef_search = 100"))

        distance_expr = DocumentChunk.embedding.cosine_distance(query_embedding)
        similarity_expr = (1.0 - distance_expr).label("score")

        filters = self._build_common_filters(
            user_id=user_id,
            document_ids=document_ids,
            category=category,
            file_extension=file_extension,
            page_number_min=page_number_min,
            page_number_max=page_number_max,
        )
        filters.append(DocumentChunk.embedding.is_not(None))
        if min_score > 0.0:
            filters.append((1.0 - distance_expr) >= min_score)

        stmt = (
            select(
                DocumentChunk.id.label("chunk_id"),
                DocumentChunk.document_id,
                Document.title.label("document_title"),
                Document.file_extension,
                Document.category,
                DocumentChunk.chunk_index,
                DocumentChunk.page_number,
                DocumentChunk.page_end,
                DocumentChunk.section_title,
                DocumentChunk.content,
                similarity_expr,
            )
            .join(Document, Document.id == DocumentChunk.document_id)
        )

        if collection_id is not None:
            stmt = stmt.join(
                CollectionDocument,
                CollectionDocument.document_id == Document.id,
            )
            filters.append(CollectionDocument.collection_id == collection_id)

        stmt = stmt.where(*filters).order_by(distance_expr.asc()).limit(top_k)

        rows = (await self.session.execute(stmt)).all()
        return [
            SearchChunkMatch(
                chunk_id=row.chunk_id,
                document_id=row.document_id,
                document_title=row.document_title,
                file_extension=row.file_extension,
                category=row.category,
                chunk_index=row.chunk_index,
                page_number=row.page_number,
                page_end=row.page_end,
                section_title=row.section_title,
                content=row.content,
                score=max(0.0, min(1.0, float(row.score))),
            )
            for row in rows
        ]

    async def keyword_search(
        self,
        *,
        user_id: uuid.UUID,
        query: str,
        top_k: int = 20,
        document_ids: list[uuid.UUID] | None = None,
        collection_id: uuid.UUID | None = None,
        category: str | None = None,
        file_extension: str | None = None,
        page_number_min: int | None = None,
        page_number_max: int | None = None,
    ) -> list[SearchChunkMatch]:
        """Run PostgreSQL GIN full-text search using websearch_to_tsquery and ts_rank_cd."""
        cleaned_query = query.strip()
        if not cleaned_query:
            return []

        ts_query = func.websearch_to_tsquery("english", cleaned_query)
        rank_expr = func.ts_rank_cd(DocumentChunk.content_tsv, ts_query).label("score")

        filters = self._build_common_filters(
            user_id=user_id,
            document_ids=document_ids,
            category=category,
            file_extension=file_extension,
            page_number_min=page_number_min,
            page_number_max=page_number_max,
        )
        filters.append(DocumentChunk.content_tsv.op("@@")(ts_query))

        stmt = (
            select(
                DocumentChunk.id.label("chunk_id"),
                DocumentChunk.document_id,
                Document.title.label("document_title"),
                Document.file_extension,
                Document.category,
                DocumentChunk.chunk_index,
                DocumentChunk.page_number,
                DocumentChunk.page_end,
                DocumentChunk.section_title,
                DocumentChunk.content,
                rank_expr,
            )
            .join(Document, Document.id == DocumentChunk.document_id)
        )

        if collection_id is not None:
            stmt = stmt.join(
                CollectionDocument,
                CollectionDocument.document_id == Document.id,
            )
            filters.append(CollectionDocument.collection_id == collection_id)

        stmt = stmt.where(*filters).order_by(rank_expr.desc()).limit(top_k)
        rows = (await self.session.execute(stmt)).all()

        return [
            SearchChunkMatch(
                chunk_id=row.chunk_id,
                document_id=row.document_id,
                document_title=row.document_title,
                file_extension=row.file_extension,
                category=row.category,
                chunk_index=row.chunk_index,
                page_number=row.page_number,
                page_end=row.page_end,
                section_title=row.section_title,
                content=row.content,
                score=max(0.0, float(row.score)),
            )
            for row in rows
        ]
