"""Metadata verification tests for all 11 SQLAlchemy 2.0 ORM models."""

import app.models  # noqa: F401
from app.db.base import Base

EXPECTED_TABLES = {
    "users",
    "refresh_tokens",
    "password_reset_tokens",
    "documents",
    "document_chunks",
    "collections",
    "collection_documents",
    "categories",
    "conversations",
    "messages",
    "message_sources",
    "processing_jobs",
    "audit_logs",
}


def test_all_thirteen_tables_registered() -> None:
    assert set(Base.metadata.tables.keys()) == EXPECTED_TABLES


def test_document_chunks_has_vector_fts_and_indexes() -> None:
    chunks_table = Base.metadata.tables["document_chunks"]
    col_names = set(chunks_table.columns.keys())
    assert {"id", "document_id", "user_id", "content", "content_tsv", "embedding"}.issubset(
        col_names
    )
    assert chunks_table.columns["content_tsv"].computed is not None

    index_names = {idx.name for idx in chunks_table.indexes}
    assert "ix_document_chunks_user_document" in index_names
    assert "ix_document_chunks_content_tsv" in index_names
    assert "ix_document_chunks_embedding_hnsw" in index_names


def test_user_isolation_columns_present_on_owned_tables() -> None:
    owned_tables = [
        "refresh_tokens",
        "documents",
        "document_chunks",
        "collections",
        "conversations",
        "messages",
        "processing_jobs",
        "audit_logs",
    ]
    for table_name in owned_tables:
        assert "user_id" in Base.metadata.tables[table_name].columns
