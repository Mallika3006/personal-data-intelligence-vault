"""Unit tests for Argon2id password hashing, JWT tokens, and ownership guards."""

import uuid
from datetime import timedelta

import jwt
import pytest
from app.core.config import Settings
from app.core.exceptions import NotFoundError, UnauthorizedError
from app.models.user import User
from app.security.dependencies import ensure_resource_owner
from app.security.password import (
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)
from app.security.tokens import (
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_token,
)


def test_argon2_hash_and_verify() -> None:
    hashed = hash_password("StrongPass123!")
    assert hashed.startswith("$argon2id$")
    assert verify_password("StrongPass123!", hashed) is True
    assert verify_password("WrongPass123!", hashed) is False
    assert verify_password("StrongPass123!", "corrupted-hash") is False
    assert needs_rehash(hashed) is False


@pytest.mark.parametrize(
    "weak_password",
    [
        "Short1",
        "alllowercase1",
        "ALLUPPERCASE1",
        "NoDigitsHere!",
    ],
)
def test_password_strength_rejects_weak_passwords(weak_password: str) -> None:
    with pytest.raises(ValueError):
        validate_password_strength(weak_password)


def test_jwt_access_token_roundtrip_and_invalid_cases(tmp_path) -> None:
    settings = Settings(
        secret_key="unit-test-secret-key-with-sufficient-entropy-123456",
        upload_storage_dir=tmp_path,
    )
    user_id = uuid.uuid4()
    token, expires_in = create_access_token(
        user_id=user_id,
        email="alice@example.com",
        role="user",
        settings=settings,
    )
    assert expires_in == settings.access_token_expire_minutes * 60

    claims = decode_access_token(token, settings)
    assert claims.user_id == user_id
    assert claims.email == "alice@example.com"
    assert claims.role == "user"

    # Expired token
    expired, _ = create_access_token(
        user_id=user_id,
        email="alice@example.com",
        role="user",
        settings=settings,
        expires_delta=timedelta(seconds=-10),
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(expired, settings)

    # Wrong signing secret
    other_settings = settings.model_copy(
        update={"secret_key": "different-signing-key-with-sufficient-entropy-9876"}
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(token, other_settings)

    # Wrong token type claim
    wrong_type_jwt = jwt.encode(
        {
            "sub": str(user_id),
            "type": "refresh",
            "jti": str(uuid.uuid4()),
            "iat": 1700000000,
            "exp": 9999999999,
        },
        settings.secret_key,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(UnauthorizedError):
        decode_access_token(wrong_type_jwt, settings)


def test_opaque_token_hashing_and_resource_ownership_guard() -> None:
    raw = generate_opaque_token()
    assert len(raw) >= 40
    assert hash_token(raw) == hash_token(raw)
    assert hash_token(raw) != raw

    owner_id = uuid.uuid4()
    other_id = uuid.uuid4()
    user = User(
        id=owner_id,
        email="owner@example.com",
        password_hash="hash",
        full_name="Owner",
    )
    ensure_resource_owner(owner_id, user)
    with pytest.raises(NotFoundError):
        ensure_resource_owner(other_id, user)
