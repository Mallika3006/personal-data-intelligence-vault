"""Application audit logging service."""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.audit_repository import AuditRepository
from app.security.dependencies import ClientMetadata


class AuditService:
    """Records security and domain activity events into audit_logs."""

    def __init__(self, session: AsyncSession) -> None:
        self.repo = AuditRepository(session)

    async def record(
        self,
        *,
        user_id: uuid.UUID | None,
        action: str,
        status: str,
        resource_type: str | None = None,
        resource_id: uuid.UUID | None = None,
        client_meta: ClientMetadata | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        await self.repo.create_log(
            user_id=user_id,
            action=action,
            status=status,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=client_meta.ip_address if client_meta else None,
            user_agent=client_meta.user_agent if client_meta else None,
            details=details,
        )

    async def list_user_logs(
        self,
        *,
        user_id: uuid.UUID,
        limit: int = 20,
        offset: int = 0,
    ):
        return await self.repo.list_for_user(user_id=user_id, limit=limit, offset=offset)
