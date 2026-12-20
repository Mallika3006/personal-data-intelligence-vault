"""Authenticated document collections API routes."""

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import CurrentUser, DbSession, RequestClientMeta
from app.schemas.collection import (
    CollectionCreateRequest,
    CollectionDetailResponse,
    CollectionDocumentsRequest,
    CollectionListResponse,
    CollectionResponse,
    CollectionUpdateRequest,
)
from app.services.collection_service import CollectionService

router = APIRouter(prefix="/collections", tags=["Collections"])


def get_collection_service(session: DbSession) -> CollectionService:
    return CollectionService(session)


@router.post("", response_model=CollectionResponse, status_code=status.HTTP_201_CREATED)
async def create_collection(
    payload: CollectionCreateRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: CollectionService = Depends(get_collection_service),
) -> CollectionResponse:
    """Create a user-owned document collection."""
    return await service.create_collection(
        current_user=current_user,
        payload=payload,
        client_meta=client_meta,
    )


@router.get("", response_model=CollectionListResponse, status_code=status.HTTP_200_OK)
async def list_collections(
    current_user: CurrentUser,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    service: CollectionService = Depends(get_collection_service),
) -> CollectionListResponse:
    """List user-owned collections with document counts and storage totals."""
    return await service.list_collections(
        current_user=current_user,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{collection_id}",
    response_model=CollectionDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def get_collection(
    collection_id: uuid.UUID,
    current_user: CurrentUser,
    service: CollectionService = Depends(get_collection_service),
) -> CollectionDetailResponse:
    """Retrieve a user-owned collection and its member documents."""
    return await service.get_collection_detail(
        current_user=current_user,
        collection_id=collection_id,
    )


@router.patch(
    "/{collection_id}",
    response_model=CollectionDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def update_collection(
    collection_id: uuid.UUID,
    payload: CollectionUpdateRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: CollectionService = Depends(get_collection_service),
) -> CollectionDetailResponse:
    """Rename or update metadata for a user-owned collection."""
    return await service.update_collection(
        current_user=current_user,
        collection_id=collection_id,
        payload=payload,
        client_meta=client_meta,
    )


@router.delete("/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_collection(
    collection_id: uuid.UUID,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: CollectionService = Depends(get_collection_service),
) -> None:
    """Delete a user-owned collection without deleting underlying documents."""
    await service.delete_collection(
        current_user=current_user,
        collection_id=collection_id,
        client_meta=client_meta,
    )


@router.post(
    "/{collection_id}/documents",
    response_model=CollectionDetailResponse,
    status_code=status.HTTP_200_OK,
)
async def add_documents_to_collection(
    collection_id: uuid.UUID,
    payload: CollectionDocumentsRequest,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: CollectionService = Depends(get_collection_service),
) -> CollectionDetailResponse:
    """Add user-owned documents into a user-owned collection."""
    return await service.add_documents(
        current_user=current_user,
        collection_id=collection_id,
        document_ids=payload.document_ids,
        client_meta=client_meta,
    )


@router.delete(
    "/{collection_id}/documents/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_document_from_collection(
    collection_id: uuid.UUID,
    document_id: uuid.UUID,
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    service: CollectionService = Depends(get_collection_service),
) -> None:
    """Remove a document from a user-owned collection."""
    await service.remove_document(
        current_user=current_user,
        collection_id=collection_id,
        document_id=document_id,
        client_meta=client_meta,
    )
