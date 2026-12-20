"""Repository executing real SQL aggregations for user-scoped vault analytics."""

import uuid
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.models.chat import Conversation, Message, MessageSource
from app.models.collection import Collection
from app.models.document import Document
from app.models.job import ProcessingJob


class AnalyticsRepository:
    """Aggregates live PostgreSQL metrics strictly scoped to user_id."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_overview_counts(self, *, user_id: uuid.UUID) -> dict:
        doc_row = (
            await self.session.execute(
                select(
                    func.count(Document.id),
                    func.coalesce(func.sum(Document.file_size_bytes), 0),
                    func.coalesce(func.sum(Document.chunk_count), 0),
                    func.coalesce(func.sum(Document.word_count), 0),
                ).where(Document.user_id == user_id)
            )
        ).one()

        scalar_row = (
            await self.session.execute(
                select(
                    select(func.count(Collection.id))
                    .where(Collection.user_id == user_id)
                    .scalar_subquery()
                    .label("total_collections"),
                    select(func.count(Conversation.id))
                    .where(Conversation.user_id == user_id)
                    .scalar_subquery()
                    .label("total_conversations"),
                    select(func.count(Message.id))
                    .where(Message.user_id == user_id, Message.role == "user")
                    .scalar_subquery()
                    .label("total_ai_queries"),
                    select(func.count(AuditLog.id))
                    .where(AuditLog.user_id == user_id, AuditLog.action == "rag.query")
                    .scalar_subquery()
                    .label("stateless_rag_queries"),
                )
            )
        ).one()
        total_collections = int(scalar_row.total_collections or 0)
        total_conversations = int(scalar_row.total_conversations or 0)
        total_ai_queries = int(scalar_row.total_ai_queries or 0)
        stateless_rag_queries = int(scalar_row.stateless_rag_queries or 0)

        status_rows = (
            await self.session.execute(
                select(Document.processing_status, func.count(Document.id))
                .where(Document.user_id == user_id)
                .group_by(Document.processing_status)
                .order_by(func.count(Document.id).desc())
            )
        ).all()

        ext_rows = (
            await self.session.execute(
                select(Document.file_extension, func.count(Document.id))
                .where(Document.user_id == user_id)
                .group_by(Document.file_extension)
                .order_by(func.count(Document.id).desc())
            )
        ).all()

        cat_col = func.coalesce(Document.category, "Uncategorized")
        cat_rows = (
            await self.session.execute(
                select(cat_col, func.count(Document.id))
                .where(Document.user_id == user_id)
                .group_by(cat_col)
                .order_by(func.count(Document.id).desc())
            )
        ).all()

        status_map = {str(row[0]): int(row[1]) for row in status_rows}
        return {
            "total_documents": int(doc_row[0]),
            "total_storage_bytes": int(doc_row[1]),
            "total_chunks": int(doc_row[2]),
            "total_words": int(doc_row[3]),
            "total_collections": total_collections,
            "total_conversations": total_conversations,
            "total_ai_queries": total_ai_queries + stateless_rag_queries,
            "completed_documents": status_map.get("completed", 0),
            "processing_documents": status_map.get("pending", 0)
            + status_map.get("processing", 0),
            "failed_documents": status_map.get("failed", 0),
            "status_breakdown": [(str(r[0]), int(r[1])) for r in status_rows],
            "extension_breakdown": [(str(r[0]), int(r[1])) for r in ext_rows],
            "category_breakdown": [(str(r[0]), int(r[1])) for r in cat_rows],
        }

    async def get_daily_activity(
        self,
        *,
        user_id: uuid.UUID,
        days: int = 30,
    ) -> list[tuple[date, int, int, int]]:
        end_date = datetime.now(UTC).date()
        start_date = end_date - timedelta(days=days - 1)
        start_dt = datetime.combine(start_date, datetime.min.time(), tzinfo=UTC)

        upload_day = cast(func.timezone("UTC", Document.created_at), Date)
        upload_rows = (
            await self.session.execute(
                select(upload_day, func.count(Document.id))
                .where(Document.user_id == user_id, Document.created_at >= start_dt)
                .group_by(upload_day)
            )
        ).all()
        uploads_map = {row[0]: int(row[1]) for row in upload_rows}

        msg_day = cast(func.timezone("UTC", Message.created_at), Date)
        msg_rows = (
            await self.session.execute(
                select(msg_day, func.count(Message.id))
                .where(
                    Message.user_id == user_id,
                    Message.role == "user",
                    Message.created_at >= start_dt,
                )
                .group_by(msg_day)
            )
        ).all()
        queries_map: dict[date, int] = {row[0]: int(row[1]) for row in msg_rows}

        rag_day = cast(func.timezone("UTC", AuditLog.created_at), Date)
        rag_rows = (
            await self.session.execute(
                select(rag_day, func.count(AuditLog.id))
                .where(
                    AuditLog.user_id == user_id,
                    AuditLog.action == "rag.query",
                    AuditLog.created_at >= start_dt,
                )
                .group_by(rag_day)
            )
        ).all()
        for row in rag_rows:
            queries_map[row[0]] = queries_map.get(row[0], 0) + int(row[1])

        job_day = cast(func.timezone("UTC", ProcessingJob.created_at), Date)
        job_rows = (
            await self.session.execute(
                select(job_day, func.count(ProcessingJob.id))
                .where(
                    ProcessingJob.user_id == user_id,
                    ProcessingJob.status == "failed",
                    ProcessingJob.created_at >= start_dt,
                )
                .group_by(job_day)
            )
        ).all()
        failed_map = {row[0]: int(row[1]) for row in job_rows}

        series: list[tuple[date, int, int, int]] = []
        for offset in range(days):
            day = start_date + timedelta(days=offset)
            series.append(
                (
                    day,
                    uploads_map.get(day, 0),
                    queries_map.get(day, 0),
                    failed_map.get(day, 0),
                )
            )
        return series

    async def get_top_cited_documents(
        self,
        *,
        user_id: uuid.UUID,
        limit: int = 10,
    ) -> list[tuple[uuid.UUID, str, str, str | None, int]]:
        stmt = (
            select(
                Document.id,
                Document.title,
                Document.file_extension,
                Document.category,
                func.count(MessageSource.id).label("citation_count"),
            )
            .join(MessageSource, MessageSource.document_id == Document.id)
            .join(Message, Message.id == MessageSource.message_id)
            .where(
                Document.user_id == user_id,
                Message.user_id == user_id,
            )
            .group_by(Document.id, Document.title, Document.file_extension, Document.category)
            .order_by(func.count(MessageSource.id).desc())
            .limit(limit)
        )
        rows = (await self.session.execute(stmt)).all()
        return [(row[0], str(row[1]), str(row[2]), row[3], int(row[4])) for row in rows]
