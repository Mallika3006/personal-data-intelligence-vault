"""Health check Pydantic schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class DependencyStatus(BaseModel):
    status: Literal["up", "down"]
    detail: str | None = None


class HealthLiveResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str
    timestamp: datetime


class HealthReadyResponse(BaseModel):
    status: Literal["ready", "degraded"]
    service: str
    version: str
    timestamp: datetime
    checks: dict[str, DependencyStatus]


class HealthAIResponse(BaseModel):
    openai_configured: bool
    openai_model: str
    embedding_model: str
    detail: str
