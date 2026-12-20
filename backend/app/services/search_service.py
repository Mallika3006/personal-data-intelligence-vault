"""Search service supporting semantic vector, full-text keyword, and hybrid RRF modes."""

import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingService, get_embedding_service
from app.core.config import Settings
from app.models.user import User
from app.rag.hybrid import fuse_hybrid_results, rerank_candidates
from app.repositories.document_repository import DocumentRepository
from app.repositories.search_repository import SearchRepository
from app.schemas.search import (
    SearchResultItem,
    SemanticSearchRequest,
    SemanticSearchResponse,
)
from app.security.dependencies import ClientMetadata
from app.services.audit_service import AuditService


def _build_snippet(content: str, max_chars: int = 320) -> str:
    cleaned = " ".join(content.split())
    if len(cleaned) <= max_chars:
        return cleaned
    return f"{cleaned[: max_chars - 3].rstrip()}..."


class SearchService:
    """Executes user-isolated semantic, keyword, or hybrid search over pgvector + FTS."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        embedding_service: EmbeddingService | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.search_repo = SearchRepository(session)
        self.doc_repo = DocumentRepository(session)
        self.audit = AuditService(session)
        self.embedder = embedding_service or get_embedding_service(settings)

    async def search(
        self,
        *,
        current_user: User,
        payload: SemanticSearchRequest,
        client_meta: ClientMetadata,
    ) -> SemanticSearchResponse:
        if payload.collection_id is not None:
            await self.doc_repo.verify_collection_ownership(
                collection_id=payload.collection_id,
                user_id=current_user.id,
            )

        results: list[SearchResultItem] = []

        if payload.mode == "semantic":
            query_embedding = await asyncio.to_thread(self.embedder.embed_query, payload.query)
            matches = await self.search_repo.semantic_search(
                user_id=current_user.id,
                query_embedding=query_embedding,
                top_k=payload.top_k,
                document_ids=payload.document_ids,
                collection_id=payload.collection_id,
                category=payload.category,
                file_extension=payload.file_extension,
                page_number_min=payload.page_number_min,
                page_number_max=payload.page_number_max,
                min_score=payload.min_score,
            )
            results = [
                SearchResultItem(
                    chunk_id=m.chunk_id,
                    document_id=m.document_id,
                    document_title=m.document_title,
                    file_extension=m.file_extension,
                    category=m.category,
                    chunk_index=m.chunk_index,
                    page_number=m.page_number,
                    page_end=m.page_end,
                    section_title=m.section_title,
                    snippet=_build_snippet(m.content),
                    content=m.content,
                    similarity_score=round(m.score, 4),
                    vector_score=round(m.score, 4),
                    keyword_score=None,
                )
                for m in matches
            ]

        elif payload.mode == "keyword":
            matches = await self.search_repo.keyword_search(
                user_id=current_user.id,
                query=payload.query,
                top_k=payload.top_k,
                document_ids=payload.document_ids,
                collection_id=payload.collection_id,
                category=payload.category,
                file_extension=payload.file_extension,
                page_number_min=payload.page_number_min,
                page_number_max=payload.page_number_max,
            )
            max_kw = max((m.score for m in matches), default=1.0) or 1.0
            results = [
                SearchResultItem(
                    chunk_id=m.chunk_id,
                    document_id=m.document_id,
                    document_title=m.document_title,
                    file_extension=m.file_extension,
                    category=m.category,
                    chunk_index=m.chunk_index,
                    page_number=m.page_number,
                    page_end=m.page_end,
                    section_title=m.section_title,
                    snippet=_build_snippet(m.content),
                    content=m.content,
                    similarity_score=round(min(1.0, m.score / max_kw), 4),
                    vector_score=None,
                    keyword_score=round(m.score, 4),
                )
                for m in matches
            ]

        else:  # hybrid
            query_embedding = await asyncio.to_thread(self.embedder.embed_query, payload.query)
            vector_hits = await self.search_repo.semantic_search(
                user_id=current_user.id,
                query_embedding=query_embedding,
                top_k=max(payload.top_k, self.settings.vector_top_k),
                document_ids=payload.document_ids,
                collection_id=payload.collection_id,
                category=payload.category,
                file_extension=payload.file_extension,
                page_number_min=payload.page_number_min,
                page_number_max=payload.page_number_max,
                min_score=payload.min_score,
            )
            keyword_hits = await self.search_repo.keyword_search(
                user_id=current_user.id,
                query=payload.query,
                top_k=max(payload.top_k, self.settings.keyword_top_k),
                document_ids=payload.document_ids,
                collection_id=payload.collection_id,
                category=payload.category,
                file_extension=payload.file_extension,
                page_number_min=payload.page_number_min,
                page_number_max=payload.page_number_max,
            )
            fused = fuse_hybrid_results(
                vector_hits=vector_hits,
                keyword_hits=keyword_hits,
                rrf_k=self.settings.rrf_k,
                top_k=max(payload.top_k * 2, self.settings.hybrid_top_k),
            )
            reranked = rerank_candidates(
                query=payload.query,
                candidates=fused,
                top_k=payload.top_k,
                enforce_diversity=False,
            )
            results = [
                SearchResultItem(
                    chunk_id=r.chunk_id,
                    document_id=r.document_id,
                    document_title=r.document_title,
                    file_extension=r.file_extension,
                    category=r.category,
                    chunk_index=r.chunk_index,
                    page_number=r.page_number,
                    page_end=r.page_end,
                    section_title=r.section_title,
                    snippet=_build_snippet(r.content),
                    content=r.content,
                    similarity_score=round(r.rerank_score, 4),
                    vector_score=round(r.vector_score, 4) if r.vector_score is not None else None,
                    keyword_score=(
                        round(r.keyword_score, 4) if r.keyword_score is not None else None
                    ),
                )
                for r in reranked
            ]

        await self.audit.record(
            user_id=current_user.id,
            action=f"search.{payload.mode}",
            status="success",
            resource_type="search",
            client_meta=client_meta,
            details={
                "query_length": len(payload.query),
                "top_k": payload.top_k,
                "result_count": len(results),
            },
        )
        await self.session.commit()

        return SemanticSearchResponse(
            query=payload.query,
            mode=payload.mode,
            total=len(results),
            results=results,
        )

    async def semantic_search(
        self,
        *,
        current_user: User,
        payload: SemanticSearchRequest,
        client_meta: ClientMetadata,
    ) -> SemanticSearchResponse:
        forced = payload.model_copy(update={"mode": "semantic"})
        return await self.search(
            current_user=current_user,
            payload=forced,
            client_meta=client_meta,
        )
