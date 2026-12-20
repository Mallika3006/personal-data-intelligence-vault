"""Hybrid search Reciprocal Rank Fusion (RRF) and composite relevance reranker."""

import re
import uuid
from dataclasses import dataclass

from app.repositories.search_repository import SearchChunkMatch

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


@dataclass(frozen=True, slots=True)
class RankedChunk:
    """Chunk scored across vector, keyword, RRF, and composite reranking signals."""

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
    vector_score: float | None
    keyword_score: float | None
    rrf_score: float
    rerank_score: float


def _tokenize_terms(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def fuse_hybrid_results(
    *,
    vector_hits: list[SearchChunkMatch],
    keyword_hits: list[SearchChunkMatch],
    rrf_k: int = 60,
    vector_weight: float = 1.0,
    keyword_weight: float = 1.0,
    top_k: int = 12,
) -> list[RankedChunk]:
    """Combine dense vector and full-text keyword ranked lists via Reciprocal Rank Fusion."""
    merged: dict[uuid.UUID, dict[str, object]] = {}

    for rank, hit in enumerate(vector_hits, start=1):
        entry = merged.setdefault(
            hit.chunk_id,
            {
                "match": hit,
                "vector_score": hit.score,
                "keyword_score": None,
                "rrf": 0.0,
            },
        )
        entry["vector_score"] = hit.score
        entry["rrf"] = float(entry["rrf"]) + (vector_weight / (rrf_k + rank))

    for rank, hit in enumerate(keyword_hits, start=1):
        entry = merged.setdefault(
            hit.chunk_id,
            {
                "match": hit,
                "vector_score": None,
                "keyword_score": hit.score,
                "rrf": 0.0,
            },
        )
        entry["keyword_score"] = hit.score
        entry["rrf"] = float(entry["rrf"]) + (keyword_weight / (rrf_k + rank))

    fused: list[RankedChunk] = []
    for item in merged.values():
        m = item["match"]
        assert isinstance(m, SearchChunkMatch)
        rrf_val = float(item["rrf"])
        fused.append(
            RankedChunk(
                chunk_id=m.chunk_id,
                document_id=m.document_id,
                document_title=m.document_title,
                file_extension=m.file_extension,
                category=m.category,
                chunk_index=m.chunk_index,
                page_number=m.page_number,
                page_end=m.page_end,
                section_title=m.section_title,
                content=m.content,
                vector_score=(
                    float(item["vector_score"]) if item["vector_score"] is not None else None
                ),
                keyword_score=(
                    float(item["keyword_score"]) if item["keyword_score"] is not None else None
                ),
                rrf_score=rrf_val,
                rerank_score=rrf_val,
            )
        )

    fused.sort(
        key=lambda c: (
            c.rrf_score,
            c.vector_score or 0.0,
            c.keyword_score or 0.0,
        ),
        reverse=True,
    )
    return fused[:top_k]


def rerank_candidates(
    *,
    query: str,
    candidates: list[RankedChunk],
    top_k: int = 6,
    max_per_document: int = 3,
    enforce_diversity: bool = True,
) -> list[RankedChunk]:
    """Rerank fused candidates using RRF, vector similarity, term overlap, and diversity."""
    if not candidates:
        return []

    query_terms = _tokenize_terms(query)
    cleaned_query = " ".join(query.lower().split())
    max_rrf = max(c.rrf_score for c in candidates) or 1.0
    max_kw = max((c.keyword_score or 0.0) for c in candidates) or 1.0

    scored: list[RankedChunk] = []
    for cand in candidates:
        norm_rrf = cand.rrf_score / max_rrf
        vec_signal = cand.vector_score or 0.0
        kw_signal = (cand.keyword_score or 0.0) / max_kw if cand.keyword_score else 0.0

        content_lower = cand.content.lower()
        content_terms = _tokenize_terms(content_lower)
        term_coverage = (
            len(query_terms.intersection(content_terms)) / len(query_terms)
            if query_terms
            else 0.0
        )
        exact_phrase_bonus = (
            0.08
            if (len(cleaned_query) >= 6 and cleaned_query in content_lower)
            else 0.0
        )

        composite = (
            0.45 * norm_rrf
            + 0.30 * vec_signal
            + 0.15 * kw_signal
            + 0.10 * term_coverage
            + exact_phrase_bonus
        )

        scored.append(
            RankedChunk(
                chunk_id=cand.chunk_id,
                document_id=cand.document_id,
                document_title=cand.document_title,
                file_extension=cand.file_extension,
                category=cand.category,
                chunk_index=cand.chunk_index,
                page_number=cand.page_number,
                page_end=cand.page_end,
                section_title=cand.section_title,
                content=cand.content,
                vector_score=cand.vector_score,
                keyword_score=cand.keyword_score,
                rrf_score=cand.rrf_score,
                rerank_score=round(min(1.0, composite), 6),
            )
        )

    scored.sort(key=lambda c: c.rerank_score, reverse=True)

    if not enforce_diversity or len({c.document_id for c in scored}) <= 1:
        return scored[:top_k]

    selected: list[RankedChunk] = []
    overflow: list[RankedChunk] = []
    per_doc_counts: dict[uuid.UUID, int] = {}

    for item in scored:
        count = per_doc_counts.get(item.document_id, 0)
        if count < max_per_document:
            selected.append(item)
            per_doc_counts[item.document_id] = count + 1
            if len(selected) >= top_k:
                break
        else:
            overflow.append(item)

    if len(selected) < top_k:
        for item in overflow:
            selected.append(item)
            if len(selected) >= top_k:
                break

    return selected
