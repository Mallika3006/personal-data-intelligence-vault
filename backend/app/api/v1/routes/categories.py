"""Authenticated user-defined document categories API routes."""

import uuid

from fastapi import APIRouter, Depends, status

from app.api.deps import CurrentUser, DbSession, RequestClientMeta
from app.schemas.category import (
    CategoryCreateRequest,
    CategoryListResponse,
    CategoryResponse,
    CategoryUpdateRequest,
)
from app.services.category_service import CategoryService

router = APIRouter(prefix="/categories", tags=["Categories"])


def get_category_service(session: DbSession) -> CategoryService:
    return CategoryService(session)


@router.post("", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
async def create_category(
    payload: CategoryCreateRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: CategoryService = Depends(get_category_service),
) -> CategoryResponse:
    """Create a user-defined document category."""
    return await service.create_category(
        current_user=current_user,
        payload=payload,
        client_meta=client_meta,
    )


@router.get("", response_model=CategoryListResponse, status_code=status.HTTP_200_OK)
async def list_categories(
    current_user: CurrentUser,
    service: CategoryService = Depends(get_category_service),
) -> CategoryListResponse:
    """List user-defined categories with document counts plus default system taxonomy."""
    return await service.list_categories(current_user=current_user)


@router.patch("/{category_id}", response_model=CategoryResponse, status_code=status.HTTP_200_OK)
async def update_category(
    category_id: uuid.UUID,
    payload: CategoryUpdateRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: CategoryService = Depends(get_category_service),
) -> CategoryResponse:
    """Rename or update a user-defined category (synchronizing assigned documents)."""
    return await service.update_category(
        current_user=current_user,
        category_id=category_id,
        payload=payload,
        client_meta=client_meta,
    )


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(
    category_id: uuid.UUID,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: CategoryService = Depends(get_category_service),
) -> None:
    """Delete a user-defined category and unassign it from user documents."""
    await service.delete_category(
        current_user=current_user,
        category_id=category_id,
        client_meta=client_meta,
    )
