"""User profile, settings, session management, and security audit service."""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, UnauthorizedError
from app.models.user import User
from app.repositories.token_repository import TokenRepository
from app.repositories.user_repository import UserRepository
from app.schemas.user import (
    AuditLogListResponse,
    AuditLogResponse,
    ChangePasswordRequest,
    SessionResponse,
    UserResponse,
    UserUpdateRequest,
)
from app.security.dependencies import ClientMetadata
from app.security.password import hash_password, verify_password
from app.services.audit_service import AuditService


class UserService:
    """Manages authenticated user's profile, password updates, sessions, and audit logs."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.tokens = TokenRepository(session)
        self.audit = AuditService(session)

    async def update_profile(
        self,
        *,
        current_user: User,
        payload: UserUpdateRequest,
        client_meta: ClientMetadata,
    ) -> UserResponse:
        updated = await self.users.update_profile(
            current_user,
            full_name=payload.full_name,
            preferences=payload.preferences,
        )
        await self.audit.record(
            user_id=current_user.id,
            action="user.profile_updated",
            status="success",
            resource_type="user",
            resource_id=current_user.id,
            client_meta=client_meta,
        )
        await self.session.commit()
        await self.session.refresh(updated)
        return UserResponse.model_validate(updated)

    async def change_password(
        self,
        *,
        current_user: User,
        payload: ChangePasswordRequest,
        client_meta: ClientMetadata,
    ) -> None:
        if not verify_password(payload.current_password, current_user.password_hash):
            await self.audit.record(
                user_id=current_user.id,
                action="user.password_change_failed",
                status="failure",
                resource_type="user",
                resource_id=current_user.id,
                client_meta=client_meta,
            )
            await self.session.commit()
            raise UnauthorizedError(
                "Current password is incorrect.",
                code="INVALID_CURRENT_PASSWORD",
            )

        now = datetime.now(UTC)
        await self.users.update_password_hash(current_user, hash_password(payload.new_password))
        revoked_count = await self.tokens.revoke_all_for_user(
            user_id=current_user.id,
            revoked_at=now,
        )
        await self.audit.record(
            user_id=current_user.id,
            action="user.password_changed",
            status="success",
            resource_type="user",
            resource_id=current_user.id,
            client_meta=client_meta,
            details={"revoked_sessions": revoked_count},
        )
        await self.session.commit()

    async def list_sessions(self, *, current_user: User) -> list[SessionResponse]:
        sessions = await self.tokens.list_active_sessions_for_user(
            user_id=current_user.id,
            now=datetime.now(UTC),
        )
        return [SessionResponse.model_validate(item) for item in sessions]

    async def revoke_session(
        self,
        *,
        current_user: User,
        session_id: uuid.UUID,
        client_meta: ClientMetadata,
    ) -> None:
        revoked = await self.tokens.revoke_session_by_id(
            session_id=session_id,
            user_id=current_user.id,
            revoked_at=datetime.now(UTC),
        )
        if not revoked:
            # Returns 404 for nonexistent or other user's session IDs (IDOR protection).
            raise NotFoundError("Session not found.", code="SESSION_NOT_FOUND")

        await self.audit.record(
            user_id=current_user.id,
            action="user.session_revoked",
            status="success",
            resource_type="refresh_token",
            resource_id=session_id,
            client_meta=client_meta,
        )
        await self.session.commit()

    async def list_audit_logs(
        self,
        *,
        current_user: User,
        limit: int = 20,
        offset: int = 0,
    ) -> AuditLogListResponse:
        items, total = await self.audit.list_user_logs(
            user_id=current_user.id,
            limit=limit,
            offset=offset,
        )
        return AuditLogListResponse(
            items=[AuditLogResponse.model_validate(item) for item in items],
            total=total,
            limit=limit,
            offset=offset,
        )
