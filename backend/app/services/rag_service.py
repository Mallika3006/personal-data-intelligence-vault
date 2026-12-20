"""Service layer executing grounded RAG queries with audit logging."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingService
from app.ai.llm import ChatLLM
from app.core.config import Settings
from app.models.user import User
from app.rag.context import ConversationTurn
from app.rag.qa_engine import RAGEngine
from app.schemas.rag import RAGCitationResponse, RAGQueryRequest, RAGQueryResponse
from app.security.dependencies import ClientMetadata
from app.services.audit_service import AuditService


class RAGService:
    """Coordinates RAG question answering and audit recording."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        embedding_service: EmbeddingService | None = None,
        llm_client: ChatLLM | None = None,
    ) -> None:
        self.session = session
        self.audit = AuditService(session)
        self.engine = RAGEngine(
            session=session,
            settings=settings,
            embedding_service=embedding_service,
            llm_client=llm_client,
        )

    async def query(
        self,
        *,
        current_user: User,
        payload: RAGQueryRequest,
        client_meta: ClientMetadata,
    ) -> RAGQueryResponse:
        turns = [
            ConversationTurn(role=item.role, content=item.content)
            for item in payload.history
        ]
        result = await self.engine.answer_question(
            user_id=current_user.id,
            question=payload.question,
            history=turns,
            document_ids=payload.document_ids,
            collection_id=payload.collection_id,
            category=payload.category,
            top_k=payload.top_k,
        )

        await self.audit.record(
            user_id=current_user.id,
            action="rag.query",
            status="success",
            resource_type="rag",
            client_meta=client_meta,
            details={
                "question_length": len(payload.question),
                "insufficient_evidence": result.insufficient_evidence,
                "citation_count": len(result.citations),
                "injection_signals": result.injection_signals_detected,
                "latency_ms": result.latency_ms,
            },
        )
        await self.session.commit()

        return RAGQueryResponse(
            question=payload.question,
            answer=result.answer,
            insufficient_evidence=result.insufficient_evidence,
            citations=[
                RAGCitationResponse(
                    citation_index=c.citation_index,
                    chunk_id=c.chunk_id,
                    document_id=c.document_id,
                    document_title=c.document_title,
                    page_number=c.page_number,
                    page_end=c.page_end,
                    section_title=c.section_title,
                    snippet=c.snippet,
                    vector_score=c.vector_score,
                    keyword_score=c.keyword_score,
                    rerank_score=c.rerank_score,
                )
                for c in result.citations
            ],
            model_name=result.model_name,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            latency_ms=result.latency_ms,
            retrieved_chunks_count=result.retrieved_chunks_count,
            reranked_chunks_count=result.reranked_chunks_count,
            injection_signals_detected=result.injection_signals_detected,
        )
