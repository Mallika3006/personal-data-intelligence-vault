"""End-to-end grounded RAG engine combining hybrid search, reranking, and citation verification."""

import asyncio
import re
import time
import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import EmbeddingService, get_embedding_service
from app.ai.llm import ChatLLM, get_openai_chat_client
from app.core.config import Settings
from app.core.logging import get_logger
from app.rag.context import (
    INSUFFICIENT_EVIDENCE_MESSAGE,
    ConversationTurn,
    build_rag_messages,
)
from app.rag.hybrid import RankedChunk, fuse_hybrid_results, rerank_candidates
from app.repositories.document_repository import DocumentRepository
from app.repositories.search_repository import SearchRepository

logger = get_logger(__name__)

_CITATION_INDEX_RE = re.compile(r"\[(\d+)\]")
_ABSTENTION_PHRASES = (
    "do not contain sufficient evidence",
    "do not contain enough information",
    "insufficient evidence",
    "cannot answer based on the provided",
    "not mentioned in the provided documents",
)


@dataclass(frozen=True, slots=True)
class RAGCitation:
    """Verified source citation returned by the RAG engine."""

    citation_index: int
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    page_number: int | None
    page_end: int | None
    section_title: str | None
    snippet: str
    vector_score: float | None
    keyword_score: float | None
    rerank_score: float


@dataclass(frozen=True, slots=True)
class RAGResult:
    """Complete RAG answer, verified citations, and retrieval telemetry."""

    answer: str
    insufficient_evidence: bool
    citations: list[RAGCitation]
    model_name: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: int
    retrieved_chunks_count: int
    reranked_chunks_count: int
    injection_signals_detected: int


def _snippet_from_text(text: str, max_chars: int = 320) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    return f"{cleaned[: max_chars - 3].rstrip()}..."


def _build_verified_citations(
    *,
    answer_text: str,
    included_chunks: list[RankedChunk],
) -> tuple[str, list[RAGCitation], bool]:
    """Validate [n] citations in the answer against retrieved chunks and detect abstention."""
    lowered = answer_text.lower()
    if any(phrase in lowered for phrase in _ABSTENTION_PHRASES):
        return INSUFFICIENT_EVIDENCE_MESSAGE, [], True

    max_idx = len(included_chunks)
    seen_indices: list[int] = []
    invalid_indices: set[int] = set()

    for raw_num in _CITATION_INDEX_RE.findall(answer_text):
        idx = int(raw_num)
        if 1 <= idx <= max_idx:
            if idx not in seen_indices:
                seen_indices.append(idx)
        else:
            invalid_indices.add(idx)

    # Strip any hallucinated out-of-range citation brackets like [99].
    cleaned_answer = answer_text
    for bad_idx in invalid_indices:
        cleaned_answer = re.sub(rf"\s*\[{bad_idx}\]", "", cleaned_answer)
    cleaned_answer = cleaned_answer.strip()

    citations: list[RAGCitation] = []
    for idx in seen_indices:
        chunk = included_chunks[idx - 1]
        citations.append(
            RAGCitation(
                citation_index=idx,
                chunk_id=chunk.chunk_id,
                document_id=chunk.document_id,
                document_title=chunk.document_title,
                page_number=chunk.page_number,
                page_end=chunk.page_end,
                section_title=chunk.section_title,
                snippet=_snippet_from_text(chunk.content),
                vector_score=(
                    round(chunk.vector_score, 4) if chunk.vector_score is not None else None
                ),
                keyword_score=(
                    round(chunk.keyword_score, 4) if chunk.keyword_score is not None else None
                ),
                rerank_score=round(chunk.rerank_score, 4),
            )
        )

    return cleaned_answer, citations, False


class RAGEngine:
    """Orchestrates query embedding, hybrid retrieval, reranking, and grounded OpenAI QA."""

    def __init__(
        self,
        *,
        session: AsyncSession,
        settings: Settings,
        embedding_service: EmbeddingService | None = None,
        llm_client: ChatLLM | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.search_repo = SearchRepository(session)
        self.doc_repo = DocumentRepository(session)
        self.embedder = embedding_service or get_embedding_service(settings)
        self.llm = llm_client or get_openai_chat_client(settings)

    def _has_sufficient_evidence(self, candidates: list[RankedChunk]) -> bool:
        if not candidates:
            return False
        best_vector = max((c.vector_score or 0.0) for c in candidates)
        best_keyword = max((c.keyword_score or 0.0) for c in candidates)
        return best_vector >= self.settings.rag_min_evidence_vector_score or best_keyword > 0.0

    async def answer_question(
        self,
        *,
        user_id: uuid.UUID,
        question: str,
        history: list[ConversationTurn] | None = None,
        document_ids: list[uuid.UUID] | None = None,
        collection_id: uuid.UUID | None = None,
        category: str | None = None,
        top_k: int | None = None,
    ) -> RAGResult:
        started = time.perf_counter()

        if collection_id is not None:
            await self.doc_repo.verify_collection_ownership(
                collection_id=collection_id,
                user_id=user_id,
            )

        # 1. Generate BGE query embedding off the event loop.
        query_embedding = await asyncio.to_thread(self.embedder.embed_query, question)

        # 2. Hybrid retrieval (dense pgvector + PostgreSQL GIN full-text) with strict user filters.
        vector_hits = await self.search_repo.semantic_search(
            user_id=user_id,
            query_embedding=query_embedding,
            top_k=self.settings.vector_top_k,
            document_ids=document_ids,
            collection_id=collection_id,
            category=category,
        )
        keyword_hits = await self.search_repo.keyword_search(
            user_id=user_id,
            query=question,
            top_k=self.settings.keyword_top_k,
            document_ids=document_ids,
            collection_id=collection_id,
            category=category,
        )

        # 3. Hybrid RRF fusion + relevance reranking.
        fused = fuse_hybrid_results(
            vector_hits=vector_hits,
            keyword_hits=keyword_hits,
            rrf_k=self.settings.rrf_k,
            top_k=self.settings.hybrid_top_k,
        )
        reranked = rerank_candidates(
            query=question,
            candidates=fused,
            top_k=top_k or self.settings.rerank_top_k,
            enforce_diversity=not (document_ids and len(document_ids) == 1),
        )

        # 4. Pre-LLM insufficient evidence short-circuit.
        if not self._has_sufficient_evidence(reranked):
            latency_ms = int((time.perf_counter() - started) * 1000)
            return RAGResult(
                answer=INSUFFICIENT_EVIDENCE_MESSAGE,
                insufficient_evidence=True,
                citations=[],
                model_name=None,
                prompt_tokens=None,
                completion_tokens=None,
                latency_ms=latency_ms,
                retrieved_chunks_count=len(fused),
                reranked_chunks_count=len(reranked),
                injection_signals_detected=0,
            )

        # 5. Construct hardened prompt context with conversation turns.
        context_result = build_rag_messages(
            question=question,
            chunks=reranked,
            history=history,
            max_context_tokens=self.settings.rag_max_context_tokens,
        )
        if context_result.injection_signals_detected > 0:
            logger.warning(
                "Prompt injection signal detected inside retrieved document chunk(s)",
                extra={
                    "user_id": str(user_id),
                    "signal_count": context_result.injection_signals_detected,
                },
            )

        # 6. Grounded generation via OpenAI API (LangChain ChatOpenAI).
        llm_response = await self.llm.generate(context_result.messages)

        # 7. Citation verification & abstention check.
        verified_answer, citations, abstained = _build_verified_citations(
            answer_text=llm_response.content,
            included_chunks=context_result.included_chunks,
        )

        latency_ms = int((time.perf_counter() - started) * 1000)
        return RAGResult(
            answer=verified_answer,
            insufficient_evidence=abstained,
            citations=citations,
            model_name=llm_response.model_name,
            prompt_tokens=llm_response.prompt_tokens,
            completion_tokens=llm_response.completion_tokens,
            latency_ms=latency_ms,
            retrieved_chunks_count=len(fused),
            reranked_chunks_count=len(reranked),
            injection_signals_detected=context_result.injection_signals_detected,
        )
