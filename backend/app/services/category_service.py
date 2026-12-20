"""User-defined category management service."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.summarizer import DEFAULT_CATEGORIES
from app.core.exceptions import ConflictError, NotFoundError
from app.models.user import User
from app.repositories.category_repository import CategoryRepository
from app.schemas.category import (
    CategoryCreateRequest,
    CategoryListResponse,
    CategoryResponse,
    CategoryUpdateRequest,
)
from app.security.dependencies import ClientMetadata
from app.services.audit_service import AuditService


class CategoryService:
    """Manages user-defined categories with strict ownership checks."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = CategoryRepository(session)
        self.audit = AuditService(session)

    async def create_category(
        self,
        *,
        current_user: User,
        payload: CategoryCreateRequest,
        client_meta: ClientMetadata,
    ) -> CategoryResponse:
        existing = await self.repo.get_by_name_for_user(
            name=payload.name,
            user_id=current_user.id,
        )
        if existing is not None:
            raise ConflictError(
                f"Category '{payload.name}' already exists.",
                code="CATEGORY_NAME_EXISTS",
            )

        cat = await self.repo.create(
            user_id=current_user.id,
            name=payload.name,
            description=payload.description,
            color=payload.color,
        )
        await self.audit.record(
            user_id=current_user.id,
            action="category.create",
            status="success",
            resource_type="category",
            resource_id=cat.id,
            client_meta=client_meta,
            details={"name": cat.name},
        )
        await self.session.commit()
        await self.session.refresh(cat)
        return CategoryResponse(
            id=cat.id,
            name=cat.name,
            description=cat.description,
            color=cat.color,
            document_count=0,
            created_at=cat.created_at,
            updated_at=cat.updated_at,
        )

    async def list_categories(self, *, current_user: User) -> CategoryListResponse:
        rows = await self.repo.list_with_counts(user_id=current_user.id)
        items = [
            CategoryResponse(
                id=cat.id,
                name=cat.name,
                description=cat.description,
                color=cat.color,
                document_count=doc_count,
                created_at=cat.created_at,
                updated_at=cat.updated_at,
            )
            for cat, doc_count in rows
        ]
        return CategoryListResponse(
            items=items,
            default_categories=list(DEFAULT_CATEGORIES),
            total=len(items),
        )

    async def update_category(
        self,
        *,
        current_user: User,
        category_id: uuid.UUID,
        payload: CategoryUpdateRequest,
        client_meta: ClientMetadata,
    ) -> CategoryResponse:
        cat = await self.repo.get_by_id_for_user(
            category_id=category_id,
            user_id=current_user.id,
        )
        if cat is None:
            raise NotFoundError("Category not found.", code="CATEGORY_NOT_FOUND")

        old_name = cat.name
        if payload.name is not None and payload.name.lower() != old_name.lower():
            dup = await self.repo.get_by_name_for_user(
                name=payload.name,
                user_id=current_user.id,
            )
            if dup is not None and dup.id != cat.id:
                raise ConflictError(
                    f"Category '{payload.name}' already exists.",
                    code="CATEGORY_NAME_EXISTS",
                )
            cat.name = payload.name
            await self.repo.rename_documents_category(
                user_id=current_user.id,
                old_name=old_name,
                new_name=payload.name,
            )

        if payload.description is not None:
            cat.description = payload.description.strip() or None
        if payload.color is not None:
            cat.color = payload.color

        await self.audit.record(
            user_id=current_user.id,
            action="category.update",
            status="success",
            resource_type="category",
            resource_id=cat.id,
            client_meta=client_meta,
            details={"name": cat.name},
        )
        await self.session.commit()
        await self.session.refresh(cat)
        rows = await self.repo.list_with_counts(user_id=current_user.id)
        count = next((c for item, c in rows if item.id == cat.id), 0)
        return CategoryResponse(
            id=cat.id,
            name=cat.name,
            description=cat.description,
            color=cat.color,
            document_count=count,
            created_at=cat.created_at,
            updated_at=cat.updated_at,
        )

    async def delete_category(
        self,
        *,
        current_user: User,
        category_id: uuid.UUID,
        client_meta: ClientMetadata,
    ) -> None:
        cat = await self.repo.get_by_id_for_user(
            category_id=category_id,
            user_id=current_user.id,
        )
        if cat is None:
            raise NotFoundError("Category not found.", code="CATEGORY_NOT_FOUND")

        name = cat.name
        await self.repo.rename_documents_category(
            user_id=current_user.id,
            old_name=name,
            new_name=None,
        )
        await self.repo.delete_category(cat)
        await self.audit.record(
            user_id=current_user.id,
            action="category.delete",
            status="success",
            resource_type="category",
            resource_id=category_id,
            client_meta=client_meta,
            details={"name": name},
        )
        await self.session.commit()
