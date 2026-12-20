"""Secure uploaded file validation: filename, extension, size, magic bytes, and checksum."""

import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath

import filetype

from app.core.config import Settings
from app.core.exceptions import PayloadTooLargeError, ValidationError

CANONICAL_MIME_BY_EXTENSION: dict[str, str] = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain; charset=utf-8",
    "md": "text/markdown; charset=utf-8",
}

_DISALLOWED_BINARY_SIGNATURES: tuple[bytes, ...] = (
    b"MZ",  # Windows PE/EXE/DLL
    b"\x7fELF",  # Linux ELF
    b"\xca\xfe\xba\xbe",  # Mach-O / Java class
    b"\xfe\xed\xfa",  # Mach-O
    b"%PDF-",  # PDF masquerading as txt/md
    b"PK\x03\x04",  # ZIP/DOCX/JAR masquerading as txt/md
    b"Rar!",  # RAR
    b"\x1f\x8b\x08",  # GZIP
    b"\x89PNG\r\n\x1a\n",  # PNG
    b"\xff\xd8\xff",  # JPEG
)


@dataclass(frozen=True, slots=True)
class ValidatedUpload:
    """Validated file payload ready for isolated object storage."""

    original_filename: str
    default_title: str
    extension: str
    mime_type: str
    size_bytes: int
    sha256_checksum: str
    content: bytes


def sanitize_filename(raw_filename: str | None) -> str:
    """Strip path traversal segments and unsafe characters from an uploaded filename."""
    if not raw_filename:
        raise ValidationError("Filename is required.", code="INVALID_FILENAME")
    if "\x00" in raw_filename:
        raise ValidationError("Filename contains invalid null bytes.", code="INVALID_FILENAME")

    # Strip both POSIX and Windows directory components safely.
    name = PureWindowsPath(PurePosixPath(raw_filename).name).name.strip()
    name = re.sub(r"[\x00-\x1f\x7f<>:\"/\\|?*]+", "_", name)
    if not name or name in {".", ".."}:
        raise ValidationError("Filename is invalid.", code="INVALID_FILENAME")
    return name[:255]


def sanitize_download_filename(filename: str) -> str:
    """Produce a safe filename for Content-Disposition attachment headers."""
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", filename).strip()
    return cleaned[:200] or "document"


def _validate_pdf_bytes(data: bytes) -> None:
    header_window = data[:1024]
    if b"%PDF-" not in header_window:
        raise ValidationError(
            "File signature does not match a valid PDF document.",
            code="INVALID_FILE_SIGNATURE",
        )


def _validate_docx_bytes(data: bytes) -> None:
    kind = filetype.guess(data[:4096])
    if kind is not None and kind.extension not in {"zip", "docx"}:
        raise ValidationError(
            "File signature does not match a valid DOCX document.",
            code="INVALID_FILE_SIGNATURE",
        )
    if not data.startswith(b"PK\x03\x04"):
        raise ValidationError(
            "File signature does not match a valid DOCX archive.",
            code="INVALID_FILE_SIGNATURE",
        )
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            names = set(zf.namelist())
    except zipfile.BadZipFile as exc:
        raise ValidationError(
            "DOCX file is corrupted or not a valid OpenXML archive.",
            code="CORRUPTED_DOCX",
        ) from exc

    if "[Content_Types].xml" not in names or not any(n.startswith("word/") for n in names):
        raise ValidationError(
            "Archive does not contain required DOCX structure.",
            code="INVALID_DOCX_STRUCTURE",
        )


def _validate_text_bytes(data: bytes) -> None:
    if b"\x00" in data:
        raise ValidationError(
            "Text/Markdown file contains binary null bytes.",
            code="BINARY_CONTENT_IN_TEXT",
        )
    for sig in _DISALLOWED_BINARY_SIGNATURES:
        if data.startswith(sig):
            raise ValidationError(
                "Uploaded file appears to be binary rather than text or Markdown.",
                code="INVALID_FILE_SIGNATURE",
            )
    sample = data[:1024 * 1024]
    try:
        sample.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(
            "Text/Markdown file must be valid UTF-8 encoded text.",
            code="INVALID_TEXT_ENCODING",
        ) from exc


def validate_upload_bytes(
    *,
    raw_filename: str | None,
    data: bytes,
    settings: Settings,
) -> ValidatedUpload:
    """Validate uploaded bytes against extension allowlist, size limit, and magic signatures."""
    safe_name = sanitize_filename(raw_filename)
    ext_with_dot = PurePosixPath(safe_name).suffix.lower()
    allowed = {ext.lower() for ext in settings.allowed_upload_extensions}
    if not ext_with_dot or ext_with_dot not in allowed:
        raise ValidationError(
            f"Unsupported file type '{ext_with_dot or 'none'}'. "
            f"Allowed types: {', '.join(sorted(allowed))}.",
            code="UNSUPPORTED_FILE_TYPE",
        )

    size_bytes = len(data)
    if size_bytes == 0:
        raise ValidationError("Uploaded file is empty.", code="EMPTY_FILE")

    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if size_bytes > max_bytes:
        raise PayloadTooLargeError(
            f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
            code="FILE_TOO_LARGE",
        )

    ext = ext_with_dot.lstrip(".")
    if ext == "pdf":
        _validate_pdf_bytes(data)
    elif ext == "docx":
        _validate_docx_bytes(data)
    elif ext in {"txt", "md"}:
        _validate_text_bytes(data)

    stem = PurePosixPath(safe_name).stem.strip() or safe_name
    checksum = hashlib.sha256(data).hexdigest()

    return ValidatedUpload(
        original_filename=safe_name,
        default_title=stem[:255],
        extension=ext,
        mime_type=CANONICAL_MIME_BY_EXTENSION[ext],
        size_bytes=size_bytes,
        sha256_checksum=checksum,
        content=data,
    )
