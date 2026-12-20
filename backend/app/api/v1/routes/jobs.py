"""Authenticated background processing job routes."""

import uuid
from typing import Literal

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, DbSession
from app.core.exceptions import NotFoundError
from app.repositories.job_repository import JobRepository
from app.schemas.job import ProcessingJobListResponse, ProcessingJobResponse

router = APIRouter(prefix="/jobs", tags=["Processing Jobs"])


@router.get("", response_model=ProcessingJobListResponse, status_code=status.HTTP_200_OK)
async def list_jobs(
    current_user: CurrentUser,
    session: DbSession,
    job_status: Literal["queued", "running", "completed", "failed", "cancelled"] | None = Query(
        default=None, alias="status"
    ),
    document_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> ProcessingJobListResponse:
    """List processing jobs owned by the authenticated user."""
    repo = JobRepository(session)
    items, total = await repo.list_for_user(
        user_id=current_user.id,
        status=job_status,
        document_id=document_id,
        limit=limit,
        offset=offset,
    )
    return ProcessingJobListResponse(
        items=[ProcessingJobResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{job_id}", response_model=ProcessingJobResponse, status_code=status.HTTP_200_OK)
async def get_job(
    job_id: uuid.UUID,
    current_user: CurrentUser,
    session: DbSession,
) -> ProcessingJobResponse:
    """Retrieve status and error diagnostics for a user-owned processing job."""
    repo = JobRepository(session)
    job = await repo.get_by_id_for_user(job_id=job_id, user_id=current_user.id)
    if job is None:
        raise NotFoundError("Processing job not found.", code="JOB_NOT_FOUND")
    return ProcessingJobResponse.model_validate(job)
