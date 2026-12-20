"""Authentication routes: register, login, refresh, logout, password reset, me."""

from fastapi import APIRouter, Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import AppSettings, CurrentUser, DbSession, RequestClientMeta
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    PasswordResetRequestResponse,
    RefreshRequest,
    RegisterRequest,
    TokenPairResponse,
)
from app.schemas.user import UserResponse
from app.security.rate_limit import enforce_auth_rate_limit
from app.security.tokens import decode_access_token
from app.services.auth_service import AuthService, PasswordResetNotifier

router = APIRouter(prefix="/auth", tags=["Authentication"])
_optional_bearer = HTTPBearer(auto_error=False)


def get_reset_notifier() -> PasswordResetNotifier | None:
    """Dependency hook allowing tests to capture password reset tokens."""
    return None


def get_auth_service(
    session: DbSession,
    settings: AppSettings,
    reset_notifier: PasswordResetNotifier | None = Depends(get_reset_notifier),
) -> AuthService:
    return AuthService(session=session, settings=settings, reset_notifier=reset_notifier)


async def get_optional_current_user(
    session: DbSession,
    settings: AppSettings,
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
) -> User | None:
    """Authenticate Bearer JWT if provided; return None when header is omitted."""
    if credentials is None:
        return None
    if credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Invalid authentication scheme.", code="INVALID_AUTH_SCHEME")

    claims = decode_access_token(credentials.credentials, settings)
    user = await UserRepository(session).get_by_id(claims.user_id)
    if user is None:
        raise UnauthorizedError("User account not found.", code="USER_NOT_FOUND")
    if not user.is_active:
        raise ForbiddenError("User account is inactive.", code="ACCOUNT_INACTIVE")
    return user


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_auth_rate_limit)],
)
async def register(
    payload: RegisterRequest,
    client_meta: RequestClientMeta,
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthResponse:
    """Register a new user account and issue initial access + refresh tokens."""
    return await auth_service.register(payload=payload, client_meta=client_meta)


@router.post(
    "/login",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(enforce_auth_rate_limit)],
)
async def login(
    payload: LoginRequest,
    client_meta: RequestClientMeta,
    auth_service: AuthService = Depends(get_auth_service),
) -> AuthResponse:
    """Authenticate user credentials and start a new refresh token family."""
    return await auth_service.login(payload=payload, client_meta=client_meta)


@router.post(
    "/refresh",
    response_model=TokenPairResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(enforce_auth_rate_limit)],
)
async def refresh_tokens(
    payload: RefreshRequest,
    client_meta: RequestClientMeta,
    auth_service: AuthService = Depends(get_auth_service),
) -> TokenPairResponse:
    """Rotate refresh token and issue a fresh access + refresh token pair."""
    return await auth_service.refresh(
        raw_refresh_token=payload.refresh_token,
        client_meta=client_meta,
    )


@router.post("/logout", response_model=MessageResponse, status_code=status.HTTP_200_OK)
async def logout(
    payload: LogoutRequest,
    client_meta: RequestClientMeta,
    current_user: User | None = Depends(get_optional_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    """Revoke the current refresh token family."""
    await auth_service.logout(
        raw_refresh_token=payload.refresh_token,
        current_user=current_user,
        client_meta=client_meta,
    )
    return MessageResponse(message="Logged out successfully.")


@router.post("/logout-all", response_model=MessageResponse, status_code=status.HTTP_200_OK)
async def logout_all(
    current_user: CurrentUser,
    client_meta: RequestClientMeta,
    auth_service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    """Revoke all active refresh token sessions for the authenticated user."""
    revoked = await auth_service.logout_all(current_user=current_user, client_meta=client_meta)
    return MessageResponse(message=f"Revoked {revoked} active session(s).")


@router.post(
    "/password-reset/request",
    response_model=PasswordResetRequestResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(enforce_auth_rate_limit)],
)
async def request_password_reset(
    payload: PasswordResetRequest,
    client_meta: RequestClientMeta,
    auth_service: AuthService = Depends(get_auth_service),
) -> PasswordResetRequestResponse:
    """Initiate password reset flow without revealing account existence."""
    return await auth_service.request_password_reset(
        email=payload.email,
        client_meta=client_meta,
    )


@router.post(
    "/password-reset/confirm",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(enforce_auth_rate_limit)],
)
async def confirm_password_reset(
    payload: PasswordResetConfirmRequest,
    client_meta: RequestClientMeta,
    auth_service: AuthService = Depends(get_auth_service),
) -> MessageResponse:
    """Complete password reset using a single-use token and revoke all active sessions."""
    await auth_service.confirm_password_reset(
        raw_token=payload.token,
        new_password=payload.new_password,
        client_meta=client_meta,
    )
    return MessageResponse(message="Password has been reset successfully.")


@router.get("/me", response_model=UserResponse, status_code=status.HTTP_200_OK)
async def get_authenticated_me(current_user: CurrentUser) -> UserResponse:
    """Return the currently authenticated user profile."""
    return UserResponse.model_validate(current_user)
