"""Authenticated vault analytics API routes."""

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.analytics import (
    AnalyticsActivityResponse,
    AnalyticsOverviewResponse,
    TopDocumentsResponse,
)
from app.services.analytics_service import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["Analytics"])


def get_analytics_service(session: DbSession) -> AnalyticsService:
    return AnalyticsService(session)


@router.get("/overview", response_model=AnalyticsOverviewResponse, status_code=status.HTTP_200_OK)
async def get_overview(
    current_user: CurrentUser,
    service: AnalyticsService = Depends(get_analytics_service),
) -> AnalyticsOverviewResponse:
    """Return live aggregated document, storage, chunk, and query statistics."""
    return await service.get_overview(current_user=current_user)


@router.get("/activity", response_model=AnalyticsActivityResponse, status_code=status.HTTP_200_OK)
async def get_activity(
    current_user: CurrentUser,
    days: int = Query(default=30, ge=7, le=90),
    service: AnalyticsService = Depends(get_analytics_service),
) -> AnalyticsActivityResponse:
    """Return daily time-series activity for uploads, AI queries, and failed jobs."""
    return await service.get_activity(current_user=current_user, days=days)


@router.get("/top-documents", response_model=TopDocumentsResponse, status_code=status.HTTP_200_OK)
async def get_top_documents(
    current_user: CurrentUser,
    limit: int = Query(default=10, ge=1, le=25),
    service: AnalyticsService = Depends(get_analytics_service),
) -> TopDocumentsResponse:
    """Return the user's most-cited documents across AI assistant conversations."""
    return await service.get_top_documents(current_user=current_user, limit=limit)
