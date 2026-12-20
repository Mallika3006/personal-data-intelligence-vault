"""Authentication and authorization dependencies for FastAPI routes."""

import uuid
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.exceptions import ForbiddenError, NotFoundError, UnauthorizedError
from app.core.logging import user_id_ctx
from app.db.session import get_async_session
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.security.tokens import decode_access_token

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True, slots=True)
class ClientMetadata:
    """Request metadata captured for sessions and security audit logs."""

    ip_address: str | None
    user_agent: str | None


def get_app_settings(request: Request) -> Settings:
    """Return app-scoped Settings from app.state when available."""
    state_settings = getattr(request.app.state, "settings", None)
    if isinstance(state_settings, Settings):
        return state_settings
    return get_settings()


def get_client_metadata(request: Request) -> ClientMetadata:
    """Extract client IP address and truncated User-Agent from request headers."""
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        ip_address = forwarded_for.split(",")[0].strip()[:64]
    elif request.client:
        ip_address = request.client.host[:64]
    else:
        ip_address = None
    user_agent = request.headers.get("User-Agent")
    return ClientMetadata(
        ip_address=ip_address,
        user_agent=user_agent[:512] if user_agent else None,
    )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: AsyncSession = Depends(get_async_session),
    settings: Settings = Depends(get_app_settings),
) -> User:
    """Authenticate Bearer JWT and return the active User ORM instance."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError(
            "Authentication credentials were not provided.",
            code="AUTHENTICATION_REQUIRED",
        )

    claims = decode_access_token(credentials.credentials, settings)
    user_repo = UserRepository(session)
    user = await user_repo.get_by_id(claims.user_id)
    if user is None:
        raise UnauthorizedError(
            "Authenticated user account no longer exists.",
            code="USER_NOT_FOUND",
        )
    if not user.is_active:
        raise ForbiddenError(
            "User account is inactive.",
            code="ACCOUNT_INACTIVE",
        )

    user_id_ctx.set(str(user.id))
    return user


def require_roles(*allowed_roles: str):
    """Dependency factory enforcing role-based access control."""

    async def _role_guard(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise ForbiddenError(
                "You do not have permission to perform this action.",
                code="INSUFFICIENT_PERMISSIONS",
            )
        return current_user

    return _role_guard


def ensure_resource_owner(
    owner_user_id: uuid.UUID,
    current_user: User,
    *,
    not_found_message: str = "Resource not found.",
    not_found_code: str = "RESOURCE_NOT_FOUND",
) -> None:
    """Enforce user-level ownership; returns 404 to prevent IDOR enumeration."""
    if owner_user_id != current_user.id:
        raise NotFoundError(not_found_message, code=not_found_code)
