"""Isolated object storage abstraction and local filesystem implementation."""

import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

from app.core.exceptions import NotFoundError, ValidationError


class ObjectStorage(Protocol):
    """Abstract storage interface allowing local or cloud object storage backends."""

    def save_bytes(
        self,
        *,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
        extension: str,
        data: bytes,
    ) -> str:
        """Persist bytes and return an internal relative object key."""

    def iter_chunks(self, storage_path: str, chunk_size: int = 65536) -> Iterator[bytes]:
        """Stream stored file bytes in chunks."""

    def read_bytes(self, storage_path: str) -> bytes:
        """Read full stored object bytes (used by extraction workers)."""

    def delete(self, storage_path: str) -> None:
        """Delete stored object if present."""


class LocalObjectStorage:
    """User-isolated local object storage outside any publicly served directory."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir.resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, storage_path: str) -> Path:
        candidate = (self.base_dir / storage_path).resolve()
        if not candidate.is_relative_to(self.base_dir):
            raise ValidationError("Invalid storage path.", code="INVALID_STORAGE_PATH")
        return candidate

    def save_bytes(
        self,
        *,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
        extension: str,
        data: bytes,
    ) -> str:
        clean_ext = extension.lstrip(".").lower()
        object_name = f"{uuid.uuid4().hex}.{clean_ext}"
        relative_key = f"{user_id}/{document_id}/{object_name}"
        target = self._resolve_safe_path(relative_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return relative_key

    def iter_chunks(self, storage_path: str, chunk_size: int = 65536) -> Iterator[bytes]:
        target = self._resolve_safe_path(storage_path)
        if not target.is_file():
            raise NotFoundError("Stored document file could not be found.", code="FILE_NOT_FOUND")
        with target.open("rb") as fh:
            while chunk := fh.read(chunk_size):
                yield chunk

    def read_bytes(self, storage_path: str) -> bytes:
        target = self._resolve_safe_path(storage_path)
        if not target.is_file():
            raise NotFoundError("Stored document file could not be found.", code="FILE_NOT_FOUND")
        return target.read_bytes()

    def delete(self, storage_path: str) -> None:
        target = self._resolve_safe_path(storage_path)
        if target.is_file():
            target.unlink()
        doc_dir = target.parent
        if doc_dir.is_dir() and doc_dir != self.base_dir and not any(doc_dir.iterdir()):
            doc_dir.rmdir()
