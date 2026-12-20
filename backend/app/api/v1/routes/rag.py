"""Authenticated grounded RAG question-answering endpoint."""

from fastapi import APIRouter, Depends, status

from app.ai.embeddings import EmbeddingService
from app.ai.llm import ChatLLM
from app.api.deps import AppSettings, CurrentUser, DbSession, RequestClientMeta
from app.schemas.rag import RAGQueryRequest, RAGQueryResponse
from app.services.rag_service import RAGService

router = APIRouter(prefix="/rag", tags=["RAG Engine"])


def get_rag_embedding_service() -> EmbeddingService | None:
    """Dependency hook allowing tests to inject a custom embedder."""
    return None


def get_rag_llm_client() -> ChatLLM | None:
    """Dependency hook allowing tests to inject a deterministic ChatLLM double."""
    return None


def get_rag_service(
    session: DbSession,
    settings: AppSettings,
    embedding_service: EmbeddingService | None = Depends(get_rag_embedding_service),
    llm_client: ChatLLM | None = Depends(get_rag_llm_client),
) -> RAGService:
    return RAGService(
        session=session,
        settings=settings,
        embedding_service=embedding_service,
        llm_client=llm_client,
    )


@router.post("/query", response_model=RAGQueryResponse, status_code=status.HTTP_200_OK)
async def rag_query(
    payload: RAGQueryRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: RAGService = Depends(get_rag_service),
) -> RAGQueryResponse:
    """Answer a question strictly grounded in the user's retrieved documents."""
    return await service.query(
        current_user=current_user,
        payload=payload,
        client_meta=client_meta,
    )
