"""Add composite index on documents (user_id, file_extension, processing_status).

Revision ID: 0004_search_filter_indexes
Revises: 0003_nullable_chunk_embedding
Create Date: 2026-12-19 08:40:00.000000
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004_search_filter_indexes"
down_revision: str | Sequence[str] | None = "0003_nullable_chunk_embedding"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create composite metadata filter index on documents."""
    op.create_index(
        "ix_documents_user_ext_status",
        "documents",
        ["user_id", "file_extension", "processing_status"],
        unique=False,
    )


def downgrade() -> None:
    """Drop composite metadata filter index on documents."""
    op.drop_index("ix_documents_user_ext_status", table_name="documents")
