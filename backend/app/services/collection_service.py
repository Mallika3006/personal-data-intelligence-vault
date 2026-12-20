"""Document collection service with strict user ownership checks and audit logging."""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, NotFoundError
from app.models.user import User
from app.repositories.collection_repository import CollectionRepository
from app.schemas.collection import (
    CollectionCreateRequest,
    CollectionDetailResponse,
    CollectionListResponse,
    CollectionResponse,
    CollectionUpdateRequest,
)
from app.schemas.document import DocumentResponse
from app.security.dependencies import ClientMetadata
from app.services.audit_service import AuditService


class CollectionService:
    """Manages user-defined document collections and document memberships."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.repo = CollectionRepository(session)
        self.audit = AuditService(session)

    async def create_collection(
        self,
        *,
        current_user: User,
        payload: CollectionCreateRequest,
        client_meta: ClientMetadata,
    ) -> CollectionResponse:
        existing = await self.repo.get_by_name_for_user(
            name=payload.name,
            user_id=current_user.id,
        )
        if existing is not None:
            raise ConflictError(
                f"Collection '{payload.name}' already exists.",
                code="COLLECTION_NAME_EXISTS",
            )

        col = await self.repo.create(
            user_id=current_user.id,
            name=payload.name,
            description=payload.description,
            color=payload.color,
        )
        await self.audit.record(
            user_id=current_user.id,
            action="collection.create",
            status="success",
            resource_type="collection",
            resource_id=col.id,
            client_meta=client_meta,
            details={"name": col.name},
        )
        await self.session.commit()
        await self.session.refresh(col)
        return CollectionResponse(
            id=col.id,
            name=col.name,
            description=col.description,
            color=col.color,
            document_count=0,
            total_size_bytes=0,
            created_at=col.created_at,
            updated_at=col.updated_at,
        )

    async def list_collections(
        self,
        *,
        current_user: User,
        limit: int = 50,
        offset: int = 0,
    ) -> CollectionListResponse:
        rows, total = await self.repo.list_with_stats(
            user_id=current_user.id,
            limit=limit,
            offset=offset,
        )
        items = [
            CollectionResponse(
                id=col.id,
                name=col.name,
                description=col.description,
                color=col.color,
                document_count=doc_count,
                total_size_bytes=total_bytes,
                created_at=col.created_at,
                updated_at=col.updated_at,
            )
            for col, doc_count, total_bytes in rows
        ]
        return CollectionListResponse(items=items, total=total, limit=limit, offset=offset)

    async def get_collection_detail(
        self,
        *,
        current_user: User,
        collection_id: uuid.UUID,
    ) -> CollectionDetailResponse:
        col = await self.repo.get_by_id_for_user(
            collection_id=collection_id,
            user_id=current_user.id,
        )
        if col is None:
            raise NotFoundError("Collection not found.", code="COLLECTION_NOT_FOUND")

        docs = await self.repo.list_member_documents(
            collection_id=col.id,
            user_id=current_user.id,
        )
        total_size = sum(d.file_size_bytes for d in docs)
        return CollectionDetailResponse(
            id=col.id,
            name=col.name,
            description=col.description,
            color=col.color,
            document_count=len(docs),
            total_size_bytes=total_size,
            created_at=col.created_at,
            updated_at=col.updated_at,
            documents=[DocumentResponse.model_validate(d) for d in docs],
        )

    async def update_collection(
        self,
        *,
        current_user: User,
        collection_id: uuid.UUID,
        payload: CollectionUpdateRequest,
        client_meta: ClientMetadata,
    ) -> CollectionDetailResponse:
        col = await self.repo.get_by_id_for_user(
            collection_id=collection_id,
            user_id=current_user.id,
        )
        if col is None:
            raise NotFoundError("Collection not found.", code="COLLECTION_NOT_FOUND")

        if payload.name is not None and payload.name.lower() != col.name.lower():
            dup = await self.repo.get_by_name_for_user(
                name=payload.name,
                user_id=current_user.id,
            )
            if dup is not None and dup.id != col.id:
                raise ConflictError(
                    f"Collection '{payload.name}' already exists.",
                    code="COLLECTION_NAME_EXISTS",
                )
            col.name = payload.name

        if payload.description is not None:
            col.description = payload.description.strip() or None
        if payload.color is not None:
            col.color = payload.color

        await self.audit.record(
            user_id=current_user.id,
            action="collection.update",
            status="success",
            resource_type="collection",
            resource_id=col.id,
            client_meta=client_meta,
            details={"name": col.name},
        )
        await self.session.commit()
        await self.session.refresh(col)
        return await self.get_collection_detail(
            current_user=current_user,
            collection_id=col.id,
        )

    async def add_documents(
        self,
        *,
        current_user: User,
        collection_id: uuid.UUID,
        document_ids: list[uuid.UUID],
        client_meta: ClientMetadata,
    ) -> CollectionDetailResponse:
        col = await self.repo.get_by_id_for_user(
            collection_id=collection_id,
            user_id=current_user.id,
        )
        if col is None:
            raise NotFoundError("Collection not found.", code="COLLECTION_NOT_FOUND")

        unique_ids = list(dict.fromkeys(document_ids))
        owned_docs = await self.repo.get_owned_documents_by_ids(
            document_ids=unique_ids,
            user_id=current_user.id,
        )
        if len(owned_docs) != len(unique_ids):
            raise NotFoundError(
                "One or more target documents were not found.",
                code="DOCUMENT_NOT_FOUND",
            )

        added = await self.repo.add_documents(
            collection_id=col.id,
            document_ids=unique_ids,
        )
        await self.audit.record(
            user_id=current_user.id,
            action="collection.add_documents",
            status="success",
            resource_type="collection",
            resource_id=col.id,
            client_meta=client_meta,
            details={"added_count": added, "requested_count": len(unique_ids)},
        )
        await self.session.commit()
        return await self.get_collection_detail(
            current_user=current_user,
            collection_id=col.id,
        )

    async def remove_document(
        self,
        *,
        current_user: User,
        collection_id: uuid.UUID,
        document_id: uuid.UUID,
        client_meta: ClientMetadata,
    ) -> None:
        col = await self.repo.get_by_id_for_user(
            collection_id=collection_id,
            user_id=current_user.id,
        )
        if col is None:
            raise NotFoundError("Collection not found.", code="COLLECTION_NOT_FOUND")

        removed = await self.repo.remove_document(
            collection_id=col.id,
            document_id=document_id,
        )
        if not removed:
            raise NotFoundError(
                "Document is not in this collection.",
                code="COLLECTION_DOCUMENT_NOT_FOUND",
            )

        await self.audit.record(
            user_id=current_user.id,
            action="collection.remove_document",
            status="success",
            resource_type="collection",
            resource_id=col.id,
            client_meta=client_meta,
            details={"document_id": str(document_id)},
        )
        await self.session.commit()

    async def delete_collection(
        self,
        *,
        current_user: User,
        collection_id: uuid.UUID,
        client_meta: ClientMetadata,
    ) -> None:
        col = await self.repo.get_by_id_for_user(
            collection_id=collection_id,
            user_id=current_user.id,
        )
        if col is None:
            raise NotFoundError("Collection not found.", code="COLLECTION_NOT_FOUND")

        name = col.name
        await self.repo.detach_conversations_for_collection(
            collection_id=col.id,
            user_id=current_user.id,
        )
        await self.repo.delete_collection(col)
        await self.audit.record(
            user_id=current_user.id,
            action="collection.delete",
            status="success",
            resource_type="collection",
            resource_id=collection_id,
            client_meta=client_meta,
            details={"name": name},
        )
        await self.session.commit()
