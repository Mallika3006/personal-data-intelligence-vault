"""Add categories table, summary/category columns on documents, and multi-doc conversation scope.

Revision ID: 0005_phase8_chat_summaries_categories
Revises: 0004_search_filter_indexes
Create Date: 2026-12-19 11:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0005_summaries_categories_chat"
down_revision: str | Sequence[str] | None = "0004_search_filter_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create categories table and extend documents & conversations for Phase 8."""
    op.create_table(
        "categories",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("color", sa.String(length=16), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_categories_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_categories")),
    )
    op.create_index(
        "uq_categories_user_name_lower",
        "categories",
        ["user_id", sa.text("lower(name)")],
        unique=True,
    )
    op.create_index(
        "ix_categories_user_created_desc",
        "categories",
        ["user_id", "created_at"],
        unique=False,
    )

    op.add_column("documents", sa.Column("category_source", sa.String(length=16), nullable=True))
    op.add_column("documents", sa.Column("detailed_summary", sa.Text(), nullable=True))
    op.add_column(
        "documents",
        sa.Column(
            "structured_summary",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )

    op.add_column(
        "conversations",
        sa.Column(
            "scoped_document_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
    )
    op.drop_constraint(
        op.f("ck_conversations_scope_type_valid"),
        "conversations",
        type_="check",
    )
    op.create_check_constraint(
        "scope_type_valid",
        "conversations",
        "scope_type IN ('all', 'document', 'collection', 'documents', 'detached')",
    )


def downgrade() -> None:
    """Revert Phase 8 schema additions."""
    op.drop_constraint(
        op.f("ck_conversations_scope_type_valid"),
        "conversations",
        type_="check",
    )
    op.create_check_constraint(
        "scope_type_valid",
        "conversations",
        "scope_type IN ('all', 'document', 'collection', 'detached')",
    )
    op.drop_column("conversations", "scoped_document_ids")

    op.drop_column("documents", "structured_summary")
    op.drop_column("documents", "detailed_summary")
    op.drop_column("documents", "category_source")

    op.drop_table("categories")
