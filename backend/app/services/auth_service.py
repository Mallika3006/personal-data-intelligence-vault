"""Authentication service: registration, login, JWT/refresh rotation, logout, password reset."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import ConflictError, ForbiddenError, UnauthorizedError
from app.core.logging import get_logger
from app.models.user import User
from app.repositories.token_repository import TokenRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    PasswordResetRequestResponse,
    RegisterRequest,
    TokenPairResponse,
)
from app.schemas.user import UserResponse
from app.security.dependencies import ClientMetadata
from app.security.password import (
    hash_password,
    needs_rehash,
    verify_dummy_password,
    verify_password,
)
from app.security.tokens import create_access_token, generate_opaque_token, hash_token
from app.services.audit_service import AuditService

logger = get_logger(__name__)

PasswordResetNotifier = Callable[[str, str], None]


def _default_reset_notifier(email: str, _raw_token: str) -> None:
    """Default reset notification hook (never logs raw tokens)."""
    logger.info("Password reset token generated", extra={"email_domain": email.split("@")[-1]})


class AuthService:
    """Handles account registration, authentication, token lifecycle, and password resets."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        reset_notifier: PasswordResetNotifier | None = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.users = UserRepository(session)
        self.tokens = TokenRepository(session)
        self.audit = AuditService(session)
        self.reset_notifier = reset_notifier or _default_reset_notifier

    async def _issue_token_pair(
        self,
        *,
        user: User,
        family_id: uuid.UUID,
        client_meta: ClientMetadata,
    ) -> TokenPairResponse:
        now = datetime.now(UTC)
        access_token, expires_in = create_access_token(
            user_id=user.id,
            email=user.email,
            role=user.role,
            settings=self.settings,
        )
        raw_refresh = generate_opaque_token()
        refresh_expires = now + timedelta(days=self.settings.refresh_token_expire_days)
        await self.tokens.create_refresh_token(
            user_id=user.id,
            token_hash=hash_token(raw_refresh),
            family_id=family_id,
            expires_at=refresh_expires,
            ip_address=client_meta.ip_address,
            user_agent=client_meta.user_agent,
        )
        return TokenPairResponse(
            access_token=access_token,
            refresh_token=raw_refresh,
            expires_in=expires_in,
        )

    async def register(
        self,
        payload: RegisterRequest,
        client_meta: ClientMetadata,
    ) -> AuthResponse:
        existing = await self.users.get_by_email(payload.email)
        if existing is not None:
            raise ConflictError(
                "An account with this email already exists.",
                code="EMAIL_ALREADY_REGISTERED",
            )

        user = await self.users.create(
            email=payload.email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name,
        )
        now = datetime.now(UTC)
        await self.users.update_last_login(user, now)
        tokens = await self._issue_token_pair(
            user=user,
            family_id=uuid.uuid4(),
            client_meta=client_meta,
        )
        await self.audit.record(
            user_id=user.id,
            action="auth.register",
            status="success",
            resource_type="user",
            resource_id=user.id,
            client_meta=client_meta,
        )
        await self.session.commit()
        await self.session.refresh(user)
        return AuthResponse(user=UserResponse.model_validate(user), tokens=tokens)

    async def login(
        self,
        payload: LoginRequest,
        client_meta: ClientMetadata,
    ) -> AuthResponse:
        user = await self.users.get_by_email(payload.email)
        if user is None:
            verify_dummy_password()
            await self.audit.record(
                user_id=None,
                action="auth.login_failed",
                status="failure",
                resource_type="user",
                client_meta=client_meta,
                details={"reason": "invalid_credentials"},
            )
            await self.session.commit()
            raise UnauthorizedError(
                "Invalid email or password.",
                code="INVALID_CREDENTIALS",
            )

        if not verify_password(payload.password, user.password_hash):
            await self.audit.record(
                user_id=user.id,
                action="auth.login_failed",
                status="failure",
                resource_type="user",
                resource_id=user.id,
                client_meta=client_meta,
                details={"reason": "invalid_credentials"},
            )
            await self.session.commit()
            raise UnauthorizedError(
                "Invalid email or password.",
                code="INVALID_CREDENTIALS",
            )

        if not user.is_active:
            await self.audit.record(
                user_id=user.id,
                action="auth.login_failed",
                status="denied",
                resource_type="user",
                resource_id=user.id,
                client_meta=client_meta,
                details={"reason": "account_inactive"},
            )
            await self.session.commit()
            raise ForbiddenError(
                "User account is inactive.",
                code="ACCOUNT_INACTIVE",
            )

        if needs_rehash(user.password_hash):
            await self.users.update_password_hash(user, hash_password(payload.password))

        now = datetime.now(UTC)
        await self.users.update_last_login(user, now)
        tokens = await self._issue_token_pair(
            user=user,
            family_id=uuid.uuid4(),
            client_meta=client_meta,
        )
        await self.audit.record(
            user_id=user.id,
            action="auth.login",
            status="success",
            resource_type="user",
            resource_id=user.id,
            client_meta=client_meta,
        )
        await self.session.commit()
        await self.session.refresh(user)
        return AuthResponse(user=UserResponse.model_validate(user), tokens=tokens)

    async def refresh(
        self,
        raw_refresh_token: str,
        client_meta: ClientMetadata,
    ) -> TokenPairResponse:
        now = datetime.now(UTC)
        token_record = await self.tokens.get_refresh_token_by_hash(hash_token(raw_refresh_token))
        if token_record is None:
            raise UnauthorizedError(
                "Invalid refresh token.",
                code="INVALID_REFRESH_TOKEN",
            )

        # Reuse detection: if a previously rotated/revoked token is replayed,
        # revoke the entire token family immediately.
        if token_record.revoked_at is not None:
            revoked_count = await self.tokens.revoke_family(
                family_id=token_record.family_id,
                revoked_at=now,
            )
            await self.audit.record(
                user_id=token_record.user_id,
                action="auth.refresh_reuse_detected",
                status="denied",
                resource_type="refresh_token",
                resource_id=token_record.id,
                client_meta=client_meta,
                details={"family_id": str(token_record.family_id), "revoked_count": revoked_count},
            )
            await self.session.commit()
            raise UnauthorizedError(
                "Refresh token has already been used or revoked.",
                code="REFRESH_TOKEN_REUSED",
            )

        if token_record.expires_at <= now:
            token_record.revoked_at = now
            await self.session.commit()
            raise UnauthorizedError(
                "Refresh token has expired.",
                code="REFRESH_TOKEN_EXPIRED",
            )

        user = await self.users.get_by_id(token_record.user_id)
        if user is None:
            raise UnauthorizedError("User account not found.", code="USER_NOT_FOUND")
        if not user.is_active:
            raise ForbiddenError("User account is inactive.", code="ACCOUNT_INACTIVE")

        access_token, expires_in = create_access_token(
            user_id=user.id,
            email=user.email,
            role=user.role,
            settings=self.settings,
        )
        new_raw_refresh = generate_opaque_token()
        new_record = await self.tokens.create_refresh_token(
            user_id=user.id,
            token_hash=hash_token(new_raw_refresh),
            family_id=token_record.family_id,
            expires_at=now + timedelta(days=self.settings.refresh_token_expire_days),
            ip_address=client_meta.ip_address,
            user_agent=client_meta.user_agent,
        )
        await self.tokens.mark_refresh_token_rotated(
            old_token=token_record,
            new_token_id=new_record.id,
            revoked_at=now,
        )
        await self.audit.record(
            user_id=user.id,
            action="auth.refresh",
            status="success",
            resource_type="refresh_token",
            resource_id=new_record.id,
            client_meta=client_meta,
        )
        await self.session.commit()

        return TokenPairResponse(
            access_token=access_token,
            refresh_token=new_raw_refresh,
            expires_in=expires_in,
        )

    async def logout(
        self,
        *,
        raw_refresh_token: str,
        current_user: User | None,
        client_meta: ClientMetadata,
    ) -> None:
        now = datetime.now(UTC)
        token_record = await self.tokens.get_refresh_token_by_hash(hash_token(raw_refresh_token))
        if token_record is None:
            raise UnauthorizedError("Invalid refresh token.", code="INVALID_REFRESH_TOKEN")

        if current_user is not None and token_record.user_id != current_user.id:
            raise ForbiddenError(
                "You cannot revoke another user's session.",
                code="SESSION_OWNERSHIP_REQUIRED",
            )

        await self.tokens.revoke_family(family_id=token_record.family_id, revoked_at=now)
        await self.audit.record(
            user_id=token_record.user_id,
            action="auth.logout",
            status="success",
            resource_type="refresh_token",
            resource_id=token_record.id,
            client_meta=client_meta,
        )
        await self.session.commit()

    async def logout_all(
        self,
        *,
        current_user: User,
        client_meta: ClientMetadata,
    ) -> int:
        now = datetime.now(UTC)
        revoked_count = await self.tokens.revoke_all_for_user(
            user_id=current_user.id,
            revoked_at=now,
        )
        await self.audit.record(
            user_id=current_user.id,
            action="auth.logout_all",
            status="success",
            resource_type="user",
            resource_id=current_user.id,
            client_meta=client_meta,
            details={"revoked_sessions": revoked_count},
        )
        await self.session.commit()
        return revoked_count

    async def request_password_reset(
        self,
        *,
        email: str,
        client_meta: ClientMetadata,
    ) -> PasswordResetRequestResponse:
        user = await self.users.get_by_email(email)
        debug_token: str | None = None
        if user is not None and user.is_active:
            now = datetime.now(UTC)
            await self.tokens.invalidate_active_password_resets(user_id=user.id, used_at=now)
            raw_token = generate_opaque_token(32)
            await self.tokens.create_password_reset_token(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=now + timedelta(minutes=self.settings.password_reset_expire_minutes),
                ip_address=client_meta.ip_address,
            )
            await self.audit.record(
                user_id=user.id,
                action="auth.password_reset_requested",
                status="success",
                resource_type="user",
                resource_id=user.id,
                client_meta=client_meta,
            )
            await self.session.commit()
            self.reset_notifier(user.email, raw_token)
            if self.settings.app_env == "development" and self.settings.debug:
                debug_token = raw_token

        return PasswordResetRequestResponse(
            message=(
                "If an active account with that email exists, "
                "a password reset token has been issued."
            ),
            debug_reset_token=debug_token,
        )

    async def confirm_password_reset(
        self,
        *,
        raw_token: str,
        new_password: str,
        client_meta: ClientMetadata,
    ) -> None:
        now = datetime.now(UTC)
        record = await self.tokens.get_password_reset_by_hash(hash_token(raw_token))
        if record is None or record.used_at is not None or record.expires_at <= now:
            raise UnauthorizedError(
                "Invalid or expired password reset token.",
                code="INVALID_RESET_TOKEN",
            )

        user = await self.users.get_by_id(record.user_id)
        if user is None or not user.is_active:
            raise UnauthorizedError(
                "Invalid or expired password reset token.",
                code="INVALID_RESET_TOKEN",
            )

        await self.users.update_password_hash(user, hash_password(new_password))
        record.used_at = now
        revoked_count = await self.tokens.revoke_all_for_user(user_id=user.id, revoked_at=now)
        await self.audit.record(
            user_id=user.id,
            action="auth.password_reset_completed",
            status="success",
            resource_type="user",
            resource_id=user.id,
            client_meta=client_meta,
            details={"revoked_sessions": revoked_count},
        )
        await self.session.commit()
