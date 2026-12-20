"""Repository for user-defined categories and document category synchronization."""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.category import Category
from app.models.document import Document


class CategoryRepository:
    """Data access layer for user-defined document categories."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id_for_user(
        self,
        *,
        category_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Category | None:
        stmt = select(Category).where(
            Category.id == category_id,
            Category.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_by_name_for_user(
        self,
        *,
        name: str,
        user_id: uuid.UUID,
    ) -> Category | None:
        stmt = select(Category).where(
            Category.user_id == user_id,
            func.lower(Category.name) == name.strip().lower(),
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def create(
        self,
        *,
        user_id: uuid.UUID,
        name: str,
        description: str | None,
        color: str | None,
    ) -> Category:
        cat = Category(
            user_id=user_id,
            name=name.strip(),
            description=description.strip() if description else None,
            color=color,
        )
        self.session.add(cat)
        await self.session.flush()
        return cat

    async def list_with_counts(self, *, user_id: uuid.UUID) -> list[tuple[Category, int]]:
        stmt = (
            select(
                Category,
                func.count(Document.id).label("document_count"),
            )
            .outerjoin(
                Document,
                (Document.user_id == user_id)
                & (func.lower(Document.category) == func.lower(Category.name)),
            )
            .where(Category.user_id == user_id)
            .group_by(Category.id)
            .order_by(Category.name.asc())
        )
        rows = (await self.session.execute(stmt)).all()
        return [(row[0], int(row[1])) for row in rows]

    async def list_names_for_user(self, *, user_id: uuid.UUID) -> list[str]:
        stmt = (
            select(Category.name)
            .where(Category.user_id == user_id)
            .order_by(Category.name.asc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def rename_documents_category(
        self,
        *,
        user_id: uuid.UUID,
        old_name: str,
        new_name: str | None,
    ) -> None:
        stmt = (
            update(Document)
            .where(
                Document.user_id == user_id,
                func.lower(Document.category) == old_name.strip().lower(),
            )
            .values(
                category=new_name,
                category_source="user" if new_name is not None else None,
            )
        )
        await self.session.execute(stmt)

    async def delete_category(self, category: Category) -> None:
        await self.session.delete(category)
        await self.session.flush()
