"""User-defined Category ORM model."""

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user import User


class Category(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """User-defined document category for custom organization and auto-classification."""

    __tablename__ = "categories"
    __table_args__ = (
        Index(
            "uq_categories_user_name_lower",
            "user_id",
            func.lower("name"),
            unique=True,
        ),
        Index("ix_categories_user_created_desc", "user_id", "created_at"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    color: Mapped[str | None] = mapped_column(String(16), nullable=True)

    user: Mapped["User"] = relationship(back_populates="categories")
