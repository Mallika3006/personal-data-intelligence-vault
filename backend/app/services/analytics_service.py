"""Analytics service transforming PostgreSQL aggregations into typed responses."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.repositories.analytics_repository import AnalyticsRepository
from app.schemas.analytics import (
    AnalyticsActivityResponse,
    AnalyticsOverviewResponse,
    DailyActivityPoint,
    LabelCountItem,
    TopCitedDocumentItem,
    TopDocumentsResponse,
)


class AnalyticsService:
    """Provides real user-scoped vault analytics."""

    def __init__(self, session: AsyncSession) -> None:
        self.repo = AnalyticsRepository(session)

    async def get_overview(self, *, current_user: User) -> AnalyticsOverviewResponse:
        raw = await self.repo.get_overview_counts(user_id=current_user.id)
        return AnalyticsOverviewResponse(
            total_documents=raw["total_documents"],
            total_storage_bytes=raw["total_storage_bytes"],
            total_chunks=raw["total_chunks"],
            total_words=raw["total_words"],
            total_collections=raw["total_collections"],
            total_conversations=raw["total_conversations"],
            total_ai_queries=raw["total_ai_queries"],
            completed_documents=raw["completed_documents"],
            processing_documents=raw["processing_documents"],
            failed_documents=raw["failed_documents"],
            status_breakdown=[
                LabelCountItem(label=lbl, count=cnt) for lbl, cnt in raw["status_breakdown"]
            ],
            extension_breakdown=[
                LabelCountItem(label=lbl, count=cnt) for lbl, cnt in raw["extension_breakdown"]
            ],
            category_breakdown=[
                LabelCountItem(label=lbl, count=cnt) for lbl, cnt in raw["category_breakdown"]
            ],
        )

    async def get_activity(
        self,
        *,
        current_user: User,
        days: int = 30,
    ) -> AnalyticsActivityResponse:
        points = await self.repo.get_daily_activity(user_id=current_user.id, days=days)
        return AnalyticsActivityResponse(
            days=days,
            series=[
                DailyActivityPoint(
                    date=day,
                    uploads=uploads,
                    ai_queries=queries,
                    failed_jobs=failed,
                )
                for day, uploads, queries, failed in points
            ],
        )

    async def get_top_documents(
        self,
        *,
        current_user: User,
        limit: int = 10,
    ) -> TopDocumentsResponse:
        rows = await self.repo.get_top_cited_documents(user_id=current_user.id, limit=limit)
        return TopDocumentsResponse(
            items=[
                TopCitedDocumentItem(
                    document_id=doc_id,
                    document_title=title,
                    file_extension=ext,
                    category=cat,
                    citation_count=count,
                )
                for doc_id, title, ext, cat, count in rows
            ]
        )
