"""Unit tests for secure file validation and user-isolated local object storage."""

import io
import uuid
import zipfile
from pathlib import Path

import pytest
from app.core.config import Settings
from app.core.exceptions import NotFoundError, PayloadTooLargeError, ValidationError
from app.security.file_validation import sanitize_filename, validate_upload_bytes
from app.services.storage_service import LocalObjectStorage


def _make_minimal_docx_bytes(text: str = "Hello DOCX") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", f"<w:document>{text}</w:document>")
    return buf.getvalue()


def test_valid_pdf_docx_txt_md_pass_validation(tmp_path: Path) -> None:
    settings = Settings(upload_storage_dir=tmp_path, max_upload_size_mb=5)

    pdf = validate_upload_bytes(
        raw_filename="report.pdf",
        data=b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n",
        settings=settings,
    )
    assert pdf.extension == "pdf"
    assert pdf.mime_type == "application/pdf"
    assert pdf.default_title == "report"

    docx = validate_upload_bytes(
        raw_filename="notes.docx",
        data=_make_minimal_docx_bytes(),
        settings=settings,
    )
    assert docx.extension == "docx"
    assert "wordprocessingml" in docx.mime_type

    txt = validate_upload_bytes(
        raw_filename="notes.txt",
        data=b"Plain UTF-8 text content.",
        settings=settings,
    )
    assert txt.extension == "txt"

    md = validate_upload_bytes(
        raw_filename="README.MD",
        data=b"# Heading\n\nMarkdown body.",
        settings=settings,
    )
    assert md.extension == "md"
    assert md.mime_type == "text/markdown; charset=utf-8"


def test_filename_sanitization_strips_traversal_and_rejects_bad_names() -> None:
    assert sanitize_filename("../../etc/passwd.txt") == "passwd.txt"
    assert sanitize_filename(r"C:\Users\victim\secret.pdf") == "secret.pdf"
    with pytest.raises(ValidationError):
        sanitize_filename("bad\x00name.txt")
    with pytest.raises(ValidationError):
        sanitize_filename("..")


def test_validation_rejects_unsupported_empty_oversized_and_spoofed_files(tmp_path: Path) -> None:
    settings = Settings(upload_storage_dir=tmp_path, max_upload_size_mb=1)

    with pytest.raises(ValidationError) as exc_ext:
        validate_upload_bytes(raw_filename="script.sh", data=b"#!/bin/sh", settings=settings)
    assert exc_ext.value.code == "UNSUPPORTED_FILE_TYPE"

    with pytest.raises(ValidationError) as exc_empty:
        validate_upload_bytes(raw_filename="empty.txt", data=b"", settings=settings)
    assert exc_empty.value.code == "EMPTY_FILE"

    with pytest.raises(PayloadTooLargeError):
        validate_upload_bytes(
            raw_filename="huge.txt",
            data=b"a" * (1024 * 1024 + 10),
            settings=settings,
        )

    # Executable disguised as .pdf
    with pytest.raises(ValidationError):
        validate_upload_bytes(
            raw_filename="fake.pdf",
            data=b"MZ\x90\x00fake-exe",
            settings=settings,
        )

    # Arbitrary ZIP disguised as .docx
    bad_zip = io.BytesIO()
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("random.txt", "not a docx")
    with pytest.raises(ValidationError):
        validate_upload_bytes(
            raw_filename="fake.docx",
            data=bad_zip.getvalue(),
            settings=settings,
        )

    # Binary disguised as .md
    with pytest.raises(ValidationError):
        validate_upload_bytes(
            raw_filename="fake.md",
            data=b"%PDF-1.7\nnot markdown",
            settings=settings,
        )


def test_local_object_storage_isolation_and_traversal_guard(tmp_path: Path) -> None:
    storage = LocalObjectStorage(tmp_path / "uploads")
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    key = storage.save_bytes(
        user_id=user_id,
        document_id=doc_id,
        extension="txt",
        data=b"confidential payload",
    )
    assert key.startswith(f"{user_id}/{doc_id}/")
    assert b"".join(storage.iter_chunks(key)) == b"confidential payload"

    with pytest.raises(ValidationError):
        storage.read_bytes("../../etc/passwd")

    storage.delete(key)
    with pytest.raises(NotFoundError):
        storage.read_bytes(key)
