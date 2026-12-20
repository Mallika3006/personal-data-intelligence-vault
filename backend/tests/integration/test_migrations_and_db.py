"""Database migration and live PostgreSQL + pgvector verification tests.

Executed when RUN_DB_TESTS=1 is set in an environment with PostgreSQL + pgvector running.
"""

import os

import pytest
from app.core.config import get_settings
from sqlalchemy import create_engine, text

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with a running PostgreSQL + pgvector instance to run DB tests.",
)


def test_alembic_schema_tables_and_pgvector_present() -> None:
    settings = get_settings()
    engine = create_engine(settings.sync_database_url)
    with engine.connect() as conn:
        ext_ok = conn.execute(
            text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
        ).scalar()
        assert ext_ok is True

        tables = {
            row[0]
            for row in conn.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            ).fetchall()
        }
        expected = {
            "alembic_version",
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
        assert expected.issubset(tables)

        indexes = {
            row[0]
            for row in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE tablename = 'document_chunks'")
            ).fetchall()
        }
        assert "ix_document_chunks_embedding_hnsw" in indexes
        assert "ix_document_chunks_content_tsv" in indexes

        doc_indexes = {
            row[0]
            for row in conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE tablename = 'documents'")
            ).fetchall()
        }
        assert "ix_documents_user_ext_status" in doc_indexes
    engine.dispose()
