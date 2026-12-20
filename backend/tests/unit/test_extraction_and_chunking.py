"""Unit tests for text cleaning, PDF/DOCX/TXT/MD extraction, and token chunking."""

import io

import docx
import fitz
import pytest
from app.rag.chunker import DocumentChunker
from app.rag.cleaner import clean_extracted_text
from app.rag.extractors import (
    DocumentExtractionError,
    ExtractedSegment,
    extract_document_bytes,
)


def _create_pdf_bytes(pages: list[str]) -> bytes:
    pdf = fitz.open()
    for page_text in pages:
        page = pdf.new_page()
        if page_text:
            page.insert_text((72, 72), page_text)
    data = pdf.tobytes()
    pdf.close()
    return data


def _create_docx_bytes() -> bytes:
    doc = docx.Document()
    doc.add_heading("System Overview", level=1)
    doc.add_paragraph("Personal Data Intelligence Vault uses a modular monolith architecture.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Component"
    table.cell(0, 1).text = "Technology"
    table.cell(1, 0).text = "Vector DB"
    table.cell(1, 1).text = "pgvector"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_clean_extracted_text_normalizes_and_dehyphenates() -> None:
    raw = "Intro\x00duction\r\n\r\nThis architec-\nture   scales\t\tcleanly.\n\n\n\nEnd  "
    cleaned = clean_extracted_text(raw)
    assert "\x00" not in cleaned
    assert "architecture scales cleanly." in cleaned
    assert "\n\n\n" not in cleaned


def test_pdf_extraction_preserves_pages_and_detects_scanned_pdf() -> None:
    pdf_bytes = _create_pdf_bytes(
        [
            "Chapter One\nPage one explains vector indexing and retrieval.",
            "Chapter Two\nPage two explains hybrid search and reranking.",
        ]
    )
    result = extract_document_bytes(extension="pdf", data=pdf_bytes)
    assert result.page_count == 2
    assert len(result.segments) == 2
    assert result.segments[0].page_number == 1
    assert result.segments[1].page_number == 2
    assert "vector indexing" in result.segments[0].text
    assert "hybrid search" in result.segments[1].text

    scanned_pdf = _create_pdf_bytes(["", "   "])
    with pytest.raises(DocumentExtractionError) as exc_info:
        extract_document_bytes(extension="pdf", data=scanned_pdf)
    assert exc_info.value.error_code == "SCANNED_PDF_NO_TEXT"
    assert exc_info.value.retryable is False


def test_docx_txt_and_markdown_extraction() -> None:
    docx_res = extract_document_bytes(extension="docx", data=_create_docx_bytes())
    assert docx_res.page_count >= 1
    assert docx_res.segments[0].section_title == "System Overview"
    assert "Vector DB | pgvector" in docx_res.segments[0].text

    md_bytes = b"# RAG Pipeline\n\nHybrid search combines BM25-style FTS and dense vectors."
    md_res = extract_document_bytes(extension="md", data=md_bytes)
    assert md_res.segments[0].section_title == "RAG Pipeline"
    assert md_res.segments[0].page_number == 1

    txt_bytes = b"First paragraph.\n\nSecond paragraph with facts."
    txt_res = extract_document_bytes(extension="txt", data=txt_bytes)
    assert txt_res.word_count == 6
    assert txt_res.segments[0].page_number == 1


def test_chunker_respects_token_size_overlap_and_page_mapping() -> None:
    sentence = "Retrieval augmented generation grounds answers in verifiable user documents. "
    seg1 = ExtractedSegment(text=sentence * 18, page_number=1, section_title="Intro")
    seg2 = ExtractedSegment(text=sentence * 18, page_number=2, section_title="Details")

    chunker = DocumentChunker(target_tokens=80, overlap_tokens=20)
    chunks = chunker.chunk_segments([seg1, seg2])

    assert len(chunks) >= 4
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert all(1 <= c.token_count <= 85 for c in chunks)
    assert chunks[0].page_number == 1
    assert chunks[-1].page_end == 2
    assert any(c.section_title == "Details" for c in chunks)

    # Verify configurable overlap preserves shared boundary tokens between adjacent chunks
    words_0 = chunks[0].content.split()
    words_1 = chunks[1].content.split()
    assert set(words_0[-5:]).intersection(words_1[:15])
