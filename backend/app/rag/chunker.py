"""Token-aware recursive document chunker preserving exact page and section metadata."""

from dataclasses import dataclass

import tiktoken
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.rag.extractors import ExtractedSegment


@dataclass(frozen=True, slots=True)
class ChunkData:
    """Chunk ready for database persistence and downstream embedding."""

    chunk_index: int
    content: str
    token_count: int
    char_count: int
    page_number: int | None
    page_end: int | None
    section_title: str | None


@dataclass(frozen=True, slots=True)
class _AtomicPiece:
    text: str
    tokens: int
    page_number: int
    section_title: str | None
    from_same_segment_split: bool


class DocumentChunker:
    """Splits extracted page segments into overlapping token-bounded chunks."""

    def __init__(
        self,
        *,
        target_tokens: int = 700,
        overlap_tokens: int = 100,
        encoding_name: str = "cl100k_base",
    ) -> None:
        if target_tokens <= 0:
            raise ValueError("target_tokens must be positive.")
        if overlap_tokens < 0 or overlap_tokens >= target_tokens:
            raise ValueError("overlap_tokens must be >= 0 and < target_tokens.")

        self.target_tokens = target_tokens
        self.overlap_tokens = overlap_tokens
        self._encoding = tiktoken.get_encoding(encoding_name)
        self._splitter = RecursiveCharacterTextSplitter(
            chunk_size=target_tokens,
            chunk_overlap=overlap_tokens,
            length_function=self.count_tokens,
            separators=["\n\n", "\n", ". ", " ", ""],
        )

    def count_tokens(self, text: str) -> int:
        """Count tokens using cl100k_base encoding."""
        if not text:
            return 0
        return len(self._encoding.encode(text))

    def _tail_overlap_text(self, text: str) -> str:
        """Extract up to overlap_tokens trailing words for cross-segment overlap."""
        if self.overlap_tokens <= 0 or not text:
            return ""
        tokens = self._encoding.encode(text)
        if len(tokens) <= self.overlap_tokens:
            return text
        tail_tokens = tokens[-self.overlap_tokens :]
        return self._encoding.decode(tail_tokens).strip()

    def chunk_segments(self, segments: list[ExtractedSegment]) -> list[ChunkData]:
        """Split oversized segments and pack short pages while preserving exact page provenance."""
        if not segments:
            return []

        pieces: list[_AtomicPiece] = []
        for segment in segments:
            cleaned = segment.text.strip()
            if not cleaned:
                continue
            seg_tokens = self.count_tokens(cleaned)
            if seg_tokens <= self.target_tokens:
                pieces.append(
                    _AtomicPiece(
                        text=cleaned,
                        tokens=seg_tokens,
                        page_number=segment.page_number,
                        section_title=segment.section_title,
                        from_same_segment_split=False,
                    )
                )
            else:
                sub_texts = self._splitter.split_text(cleaned)
                for idx, sub in enumerate(sub_texts):
                    sub_clean = sub.strip()
                    if not sub_clean:
                        continue
                    pieces.append(
                        _AtomicPiece(
                            text=sub_clean,
                            tokens=self.count_tokens(sub_clean),
                            page_number=segment.page_number,
                            section_title=segment.section_title,
                            from_same_segment_split=(idx > 0),
                        )
                    )

        if not pieces:
            return []

        chunks: list[ChunkData] = []
        buf_texts: list[str] = []
        buf_pages: list[int] = []
        buf_section: str | None = None

        def flush_buffer() -> None:
            nonlocal buf_texts, buf_pages, buf_section
            if not buf_texts:
                return
            combined = "\n\n".join(buf_texts).strip()
            if combined:
                chunks.append(
                    ChunkData(
                        chunk_index=len(chunks),
                        content=combined,
                        token_count=self.count_tokens(combined),
                        char_count=len(combined),
                        page_number=min(buf_pages),
                        page_end=max(buf_pages),
                        section_title=buf_section,
                    )
                )
            buf_texts = []
            buf_pages = []
            buf_section = None

        for piece in pieces:
            if not buf_texts:
                buf_texts.append(piece.text)
                buf_pages.append(piece.page_number)
                buf_section = piece.section_title
                continue

            candidate = "\n\n".join([*buf_texts, piece.text])
            if (
                not piece.from_same_segment_split
                and self.count_tokens(candidate) <= self.target_tokens
            ):
                buf_texts.append(piece.text)
                buf_pages.append(piece.page_number)
                if piece.section_title:
                    buf_section = piece.section_title
            else:
                prev_last_text = buf_texts[-1]
                prev_last_page = buf_pages[-1]
                flush_buffer()

                # Add cross-page overlap only when transitioning across different segments
                # (same-segment splits already carry overlap from RecursiveCharacterTextSplitter).
                if not piece.from_same_segment_split and self.overlap_tokens > 0:
                    overlap_text = self._tail_overlap_text(prev_last_text)
                    bridged = (
                        f"{overlap_text}\n\n{piece.text}".strip()
                        if overlap_text
                        else piece.text
                    )
                    if overlap_text and self.count_tokens(bridged) <= self.target_tokens:
                        buf_texts.append(overlap_text)
                        buf_pages.append(prev_last_page)

                buf_texts.append(piece.text)
                buf_pages.append(piece.page_number)
                buf_section = piece.section_title

        flush_buffer()
        return chunks
