"""JWT access token creation/verification and opaque token hashing helpers."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from jwt import InvalidTokenError

from app.core.config import Settings
from app.core.exceptions import UnauthorizedError


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    """Verified claims extracted from an access JWT."""

    user_id: uuid.UUID
    email: str
    role: str
    jti: str
    expires_at: datetime


def create_access_token(
    *,
    user_id: uuid.UUID,
    email: str,
    role: str,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Create a signed HS256 JWT access token and return (token, expires_in_seconds)."""
    now = datetime.now(UTC)
    delta = expires_delta or timedelta(minutes=settings.access_token_expire_minutes)
    expires_at = now + delta
    payload = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)
    return token, max(1, int(delta.total_seconds()))


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    """Decode and validate an access JWT, raising UnauthorizedError on any failure."""
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat", "type", "jti"]},
        )
    except InvalidTokenError as exc:
        raise UnauthorizedError(
            "Invalid or expired authentication token.",
            code="INVALID_TOKEN",
        ) from exc

    if payload.get("type") != "access":
        raise UnauthorizedError(
            "Invalid token type provided.",
            code="INVALID_TOKEN_TYPE",
        )

    try:
        user_id = uuid.UUID(str(payload["sub"]))
        exp_ts = int(payload["exp"])
    except (ValueError, KeyError, TypeError) as exc:
        raise UnauthorizedError(
            "Malformed authentication token claims.",
            code="INVALID_TOKEN_CLAIMS",
        ) from exc

    return AccessTokenClaims(
        user_id=user_id,
        email=str(payload.get("email", "")),
        role=str(payload.get("role", "user")),
        jti=str(payload["jti"]),
        expires_at=datetime.fromtimestamp(exp_ts, tz=UTC),
    )


def generate_opaque_token(num_bytes: int = 48) -> str:
    """Generate a cryptographically random URL-safe token for refresh/reset flows."""
    return secrets.token_urlsafe(num_bytes)


def hash_token(raw_token: str) -> str:
    """Hash a raw opaque token using SHA-256 for safe database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
