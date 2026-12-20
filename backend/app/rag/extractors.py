"""Document text extractors for PDF, DOCX, TXT, and Markdown with page metadata."""

import io
import re
from collections.abc import Iterator
from dataclasses import dataclass

import docx
import fitz  # PyMuPDF
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.rag.cleaner import clean_extracted_text

_WORDS_PER_SYNTHETIC_PAGE = 500
_MARKDOWN_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


class DocumentExtractionError(Exception):
    """Typed extraction error indicating whether retrying is worthwhile."""

    def __init__(self, error_code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = message
        self.retryable = retryable


@dataclass(frozen=True, slots=True)
class ExtractedSegment:
    """Single cleaned text segment tied to a 1-based page number and optional heading."""

    text: str
    page_number: int
    section_title: str | None = None


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    """Complete extracted representation of a document."""

    segments: list[ExtractedSegment]
    page_count: int
    word_count: int
    preview: str


def _detect_pdf_heading(cleaned_page_text: str, current_heading: str | None) -> str | None:
    """Best-effort heading detection from the opening short title-like line of a PDF page."""
    for line in cleaned_page_text.splitlines()[:5]:
        candidate = line.strip()
        if (
            3 <= len(candidate) <= 90
            and not candidate.endswith((".", ",", ";", ":"))
            and len(candidate.split()) <= 10
        ):
            return candidate
    return current_heading


def extract_pdf_bytes(data: bytes) -> ExtractionResult:
    """Extract text page-by-page from a PDF using PyMuPDF while preserving page numbers."""
    try:
        pdf_doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise DocumentExtractionError(
            "CORRUPTED_PDF",
            f"Unable to open PDF document: {exc}",
            retryable=False,
        ) from exc

    segments: list[ExtractedSegment] = []
    current_heading: str | None = None
    try:
        total_pages = len(pdf_doc)
        if total_pages == 0:
            raise DocumentExtractionError(
                "EMPTY_PDF",
                "PDF document contains zero pages.",
                retryable=False,
            )

        for page_idx in range(total_pages):
            page = pdf_doc.load_page(page_idx)
            raw_text = page.get_text("text") or ""
            cleaned = clean_extracted_text(raw_text)
            if not cleaned:
                continue
            current_heading = _detect_pdf_heading(cleaned, current_heading)
            segments.append(
                ExtractedSegment(
                    text=cleaned,
                    page_number=page_idx + 1,
                    section_title=current_heading,
                )
            )
    finally:
        pdf_doc.close()

    if not segments:
        raise DocumentExtractionError(
            "SCANNED_PDF_NO_TEXT",
            "No extractable text found in PDF (document may be scanned images without OCR).",
            retryable=False,
        )

    return _finalize_extraction(segments=segments, page_count=total_pages)


def _iter_docx_blocks(document: docx.Document) -> Iterator[Paragraph | Table]:
    """Yield DOCX paragraphs and tables in exact document reading order."""
    body = document.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, document)
        elif isinstance(child, CT_Tbl):
            yield Table(child, document)


def extract_docx_bytes(data: bytes) -> ExtractionResult:
    """Extract paragraphs, headings, and tables from DOCX with synthetic page numbers."""
    try:
        doc = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentExtractionError(
            "CORRUPTED_DOCX",
            f"Unable to parse DOCX document: {exc}",
            retryable=False,
        ) from exc

    segments: list[ExtractedSegment] = []
    current_heading: str | None = None
    current_page_blocks: list[str] = []
    current_page_words = 0
    page_number = 1

    def flush_page() -> None:
        nonlocal current_page_blocks, current_page_words, page_number
        if current_page_blocks:
            joined = clean_extracted_text("\n\n".join(current_page_blocks))
            if joined:
                segments.append(
                    ExtractedSegment(
                        text=joined,
                        page_number=page_number,
                        section_title=current_heading,
                    )
                )
                page_number += 1
        current_page_blocks = []
        current_page_words = 0

    for block in _iter_docx_blocks(doc):
        if isinstance(block, Paragraph):
            text = clean_extracted_text(block.text)
            if not text:
                continue
            style_name = (block.style.name or "").lower() if block.style else ""
            if style_name.startswith("heading"):
                if current_page_words >= _WORDS_PER_SYNTHETIC_PAGE // 2:
                    flush_page()
                current_heading = text[:255]
            current_page_blocks.append(text)
            current_page_words += len(text.split())
        else:
            row_lines: list[str] = []
            for row in block.rows:
                cells = [clean_extracted_text(cell.text).replace("\n", " ") for cell in row.cells]
                if any(cells):
                    row_lines.append(" | ".join(cells))
            if row_lines:
                table_text = "\n".join(row_lines)
                current_page_blocks.append(table_text)
                current_page_words += len(table_text.split())

        if current_page_words >= _WORDS_PER_SYNTHETIC_PAGE:
            flush_page()

    flush_page()

    if not segments:
        raise DocumentExtractionError(
            "EMPTY_EXTRACTED_TEXT",
            "DOCX document contains no extractable text.",
            retryable=False,
        )

    return _finalize_extraction(segments=segments, page_count=len(segments))


def extract_text_or_markdown_bytes(data: bytes, *, is_markdown: bool) -> ExtractionResult:
    """Extract TXT or Markdown text, tracking headings and synthetic page boundaries."""
    decoded: str | None = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            decoded = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if decoded is None:
        raise DocumentExtractionError(
            "UNSUPPORTED_TEXT_ENCODING",
            "Unable to decode text file contents.",
            retryable=False,
        )

    cleaned_full = clean_extracted_text(decoded)
    if not cleaned_full:
        raise DocumentExtractionError(
            "EMPTY_EXTRACTED_TEXT",
            "Document contains no extractable text.",
            retryable=False,
        )

    paragraphs = [p.strip() for p in cleaned_full.split("\n\n") if p.strip()]
    segments: list[ExtractedSegment] = []
    current_heading: str | None = None
    current_blocks: list[str] = []
    current_words = 0
    page_number = 1

    def flush_page() -> None:
        nonlocal current_blocks, current_words, page_number
        if current_blocks:
            segments.append(
                ExtractedSegment(
                    text="\n\n".join(current_blocks),
                    page_number=page_number,
                    section_title=current_heading,
                )
            )
            page_number += 1
        current_blocks = []
        current_words = 0

    for para in paragraphs:
        if is_markdown:
            first_line = para.splitlines()[0].strip()
            match = _MARKDOWN_HEADING_RE.match(first_line)
            if match:
                if current_words >= _WORDS_PER_SYNTHETIC_PAGE // 2:
                    flush_page()
                current_heading = match.group(2).strip()[:255]

        current_blocks.append(para)
        current_words += len(para.split())
        if current_words >= _WORDS_PER_SYNTHETIC_PAGE:
            flush_page()

    flush_page()
    return _finalize_extraction(segments=segments, page_count=len(segments))


def extract_document_bytes(*, extension: str, data: bytes) -> ExtractionResult:
    """Dispatch document extraction by canonical file extension."""
    ext = extension.lstrip(".").lower()
    if ext == "pdf":
        return extract_pdf_bytes(data)
    if ext == "docx":
        return extract_docx_bytes(data)
    if ext == "txt":
        return extract_text_or_markdown_bytes(data, is_markdown=False)
    if ext == "md":
        return extract_text_or_markdown_bytes(data, is_markdown=True)
    raise DocumentExtractionError(
        "UNSUPPORTED_EXTENSION",
        f"Extraction not supported for '.{ext}'.",
        retryable=False,
    )


def _finalize_extraction(*, segments: list[ExtractedSegment], page_count: int) -> ExtractionResult:
    full_text = "\n\n".join(seg.text for seg in segments)
    word_count = len(full_text.split())
    preview = full_text[:1500]
    return ExtractionResult(
        segments=segments,
        page_count=max(1, page_count),
        word_count=word_count,
        preview=preview,
    )
