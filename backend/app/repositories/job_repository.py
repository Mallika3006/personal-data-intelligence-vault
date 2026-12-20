"""Repository for user-scoped ProcessingJob and DocumentChunk queries."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import DocumentChunk
from app.models.job import ProcessingJob


class JobRepository:
    """Data access layer for processing jobs and extracted document chunks."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_job(
        self,
        *,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
        job_type: str,
    ) -> ProcessingJob:
        job = ProcessingJob(
            user_id=user_id,
            document_id=document_id,
            job_type=job_type,
            status="queued",
            current_stage="queued",
            progress_pct=0,
        )
        self.session.add(job)
        await self.session.flush()
        return job

    async def get_by_id_for_user(
        self,
        *,
        job_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> ProcessingJob | None:
        stmt = select(ProcessingJob).where(
            ProcessingJob.id == job_id,
            ProcessingJob.user_id == user_id,
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def get_latest_for_document(
        self,
        *,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> ProcessingJob | None:
        stmt = (
            select(ProcessingJob)
            .where(
                ProcessingJob.document_id == document_id,
                ProcessingJob.user_id == user_id,
            )
            .order_by(ProcessingJob.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_for_user(
        self,
        *,
        user_id: uuid.UUID,
        status: str | None = None,
        document_id: uuid.UUID | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[ProcessingJob], int]:
        filters = [ProcessingJob.user_id == user_id]
        if status:
            filters.append(ProcessingJob.status == status)
        if document_id is not None:
            filters.append(ProcessingJob.document_id == document_id)

        total = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(ProcessingJob).where(*filters)
                )
            ).scalar_one()
        )
        stmt = (
            select(ProcessingJob)
            .where(*filters)
            .order_by(ProcessingJob.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self.session.execute(stmt)).scalars().all())
        return items, total

    async def list_chunks_for_document(
        self,
        *,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[DocumentChunk], int]:
        filters = [
            DocumentChunk.document_id == document_id,
            DocumentChunk.user_id == user_id,
        ]
        total = int(
            (
                await self.session.execute(
                    select(func.count()).select_from(DocumentChunk).where(*filters)
                )
            ).scalar_one()
        )
        stmt = (
            select(DocumentChunk)
            .where(*filters)
            .order_by(DocumentChunk.chunk_index.asc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self.session.execute(stmt)).scalars().all())
        return items, total
