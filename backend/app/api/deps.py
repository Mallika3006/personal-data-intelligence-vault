"""Shared FastAPI dependency injection providers."""

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import get_async_session
from app.models.user import User
from app.security.dependencies import (
    ClientMetadata,
    get_app_settings,
    get_client_metadata,
    get_current_user,
)

AppSettings = Annotated[Settings, Depends(get_app_settings)]
DbSession = Annotated[AsyncSession, Depends(get_async_session)]
CurrentUser = Annotated[User, Depends(get_current_user)]
RequestClientMeta = Annotated[ClientMetadata, Depends(get_client_metadata)]
