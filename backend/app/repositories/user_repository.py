"""Repository for User persistence and lookup queries."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


class UserRepository:
    """Data access layer for User accounts."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        stmt = select(User).where(User.id == user_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        normalized = email.strip().lower()
        stmt = select(User).where(func.lower(User.email) == normalized)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def create(
        self,
        *,
        email: str,
        password_hash: str,
        full_name: str,
        role: str = "user",
    ) -> User:
        user = User(
            email=email.strip().lower(),
            password_hash=password_hash,
            full_name=full_name.strip(),
            role=role,
        )
        self.session.add(user)
        await self.session.flush()
        return user

    async def update_last_login(self, user: User, timestamp: datetime) -> None:
        user.last_login_at = timestamp
        await self.session.flush()

    async def update_profile(
        self,
        user: User,
        *,
        full_name: str | None = None,
        preferences: dict[str, Any] | None = None,
    ) -> User:
        if full_name is not None:
            user.full_name = full_name.strip()
        if preferences is not None:
            merged = dict(user.preferences or {})
            merged.update(preferences)
            user.preferences = merged
        await self.session.flush()
        await self.session.refresh(user)
        return user

    async def update_password_hash(self, user: User, password_hash: str) -> None:
        user.password_hash = password_hash
        await self.session.flush()
