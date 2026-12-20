"""Authenticated user profile, settings, sessions, and audit log endpoints."""

import uuid

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession, RequestClientMeta
from app.schemas.auth import MessageResponse
from app.schemas.user import (
    AuditLogListResponse,
    ChangePasswordRequest,
    SessionResponse,
    UserResponse,
    UserUpdateRequest,
)
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["Users"])


@router.get("/me", response_model=UserResponse, status_code=status.HTTP_200_OK)
async def get_me(current_user: CurrentUser) -> UserResponse:
    """Return authenticated user profile and preferences."""
    return UserResponse.model_validate(current_user)


@router.patch("/me", response_model=UserResponse, status_code=status.HTTP_200_OK)
async def update_me(
    payload: UserUpdateRequest,
    current_user: CurrentUser,
    session: DbSession,
    client_meta: RequestClientMeta,
) -> UserResponse:
    """Update authenticated user's display name or preferences."""
    service = UserService(session)
    return await service.update_profile(
        current_user=current_user,
        payload=payload,
        client_meta=client_meta,
    )


@router.post("/me/change-password", response_model=MessageResponse, status_code=status.HTTP_200_OK)
async def change_password(
    payload: ChangePasswordRequest,
    current_user: CurrentUser,
    session: DbSession,
    client_meta: RequestClientMeta,
) -> MessageResponse:
    """Verify current password, update Argon2 hash, and revoke active sessions."""
    service = UserService(session)
    await service.change_password(
        current_user=current_user,
        payload=payload,
        client_meta=client_meta,
    )
    return MessageResponse(message="Password updated successfully.")


@router.get("/me/sessions", response_model=list[SessionResponse], status_code=status.HTTP_200_OK)
async def list_sessions(
    current_user: CurrentUser,
    session: DbSession,
) -> list[SessionResponse]:
    """List active refresh token sessions owned by the current user."""
    service = UserService(session)
    return await service.list_sessions(current_user=current_user)


@router.delete("/me/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_session(
    session_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
    client_meta: RequestClientMeta,
) -> None:
    """Revoke a specific session owned by the current user."""
    service = UserService(session)
    await service.revoke_session(
        current_user=current_user,
        session_id=session_id,
        client_meta=client_meta,
    )


@router.get("/me/audit-logs", response_model=AuditLogListResponse, status_code=status.HTTP_200_OK)
async def list_audit_logs(
    current_user: CurrentUser,
    session: DbSession,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> AuditLogListResponse:
    """Return paginated security and activity audit logs for the current user."""
    service = UserService(session)
    return await service.list_audit_logs(
        current_user=current_user,
        limit=limit,
        offset=offset,
    )
