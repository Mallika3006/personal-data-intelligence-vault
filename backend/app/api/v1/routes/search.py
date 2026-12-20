"""Authenticated semantic, keyword, and hybrid search API routes."""

from fastapi import APIRouter, Depends, status

from app.ai.embeddings import EmbeddingService
from app.api.deps import AppSettings, CurrentUser, DbSession, RequestClientMeta
from app.schemas.search import SemanticSearchRequest, SemanticSearchResponse
from app.services.search_service import SearchService

router = APIRouter(prefix="/search", tags=["Search"])


def get_search_embedding_service() -> EmbeddingService | None:
    """Dependency hook allowing unit/integration tests to inject a custom embedder."""
    return None


def get_search_service(
    session: DbSession,
    settings: AppSettings,
    embedding_service: EmbeddingService | None = Depends(get_search_embedding_service),
) -> SearchService:
    return SearchService(
        session=session,
        settings=settings,
        embedding_service=embedding_service,
    )


@router.post("", response_model=SemanticSearchResponse, status_code=status.HTTP_200_OK)
async def search_documents(
    payload: SemanticSearchRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: SearchService = Depends(get_search_service),
) -> SemanticSearchResponse:
    """Run user-isolated semantic, keyword, or hybrid RRF search."""
    return await service.search(
        current_user=current_user,
        payload=payload,
        client_meta=client_meta,
    )


@router.post(
    "/semantic",
    response_model=SemanticSearchResponse,
    status_code=status.HTTP_200_OK,
)
async def semantic_search(
    payload: SemanticSearchRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: SearchService = Depends(get_search_service),
) -> SemanticSearchResponse:
    """Run user-isolated pgvector cosine similarity search with metadata filters."""
    return await service.semantic_search(
        current_user=current_user,
        payload=payload,
        client_meta=client_meta,
    )
