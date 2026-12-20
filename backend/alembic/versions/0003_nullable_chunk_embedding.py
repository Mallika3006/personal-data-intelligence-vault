"""Make document_chunks.embedding nullable until embedding phase populates vectors.

Revision ID: 0003_nullable_chunk_embedding
Revises: 0002_password_reset_tokens
Create Date: 2026-12-17 21:30:00.000000
"""

from collections.abc import Sequence

import pgvector.sqlalchemy
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003_nullable_chunk_embedding"
down_revision: str | Sequence[str] | None = "0002_password_reset_tokens"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Allow NULL embeddings on extracted document_chunks before vectorization."""
    op.alter_column(
        "document_chunks",
        "embedding",
        existing_type=pgvector.sqlalchemy.vector.VECTOR(dim=384),
        nullable=True,
    )


def downgrade() -> None:
    """Restore NOT NULL constraint on document_chunks.embedding."""
    op.alter_column(
        "document_chunks",
        "embedding",
        existing_type=pgvector.sqlalchemy.vector.VECTOR(dim=384),
        nullable=False,
    )
