"""Integration tests for async document processing, Celery tasks, retries, and idempotency."""

import os
import uuid
from collections.abc import AsyncGenerator

import fitz
import pytest
from app.api.v1.routes import documents as documents_route
from app.core.config import Settings, get_settings
from app.db.session import dispose_engines, get_async_engine
from app.main import create_app
from app.workers.tasks import document_tasks
from celery.exceptions import Retry
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with PostgreSQL running to execute DB integration tests.",
)


def _make_pdf(pages: list[str]) -> bytes:
    doc = fitz.open()
    for text_body in pages:
        page = doc.new_page()
        if text_body:
            page.insert_text((72, 72), text_body)
    payload = doc.tobytes()
    doc.close()
    return payload


@pytest.fixture
async def worker_client(
    test_settings: Settings,
) -> AsyncGenerator[tuple[AsyncClient, list[tuple[uuid.UUID, uuid.UUID]], Settings], None]:
    """Provide AsyncClient that captures dispatched (document_id, job_id) tuples."""
    dispatched: list[tuple[uuid.UUID, uuid.UUID]] = []

    def capture_dispatcher(doc_id: uuid.UUID, job_id: uuid.UUID) -> str:
        dispatched.append((doc_id, job_id))
        return f"task-{job_id}"

    os.environ["POSTGRES_HOST"] = test_settings.postgres_host
    os.environ["POSTGRES_PORT"] = str(test_settings.postgres_port)
    os.environ["POSTGRES_DB"] = test_settings.postgres_db
    os.environ["POSTGRES_USER"] = test_settings.postgres_user
    os.environ["POSTGRES_PASSWORD"] = test_settings.postgres_password
    os.environ["UPLOAD_STORAGE_DIR"] = str(test_settings.upload_storage_dir)
    get_settings.cache_clear()
    await dispose_engines()

    engine = get_async_engine()
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE audit_logs, users RESTART IDENTITY CASCADE"))

    app = create_app(settings=test_settings)
    app.dependency_overrides[documents_route.get_task_dispatcher] = lambda: capture_dispatcher

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, dispatched, test_settings

    app.dependency_overrides.clear()
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE audit_logs, users RESTART IDENTITY CASCADE"))
    await dispose_engines()
    get_settings.cache_clear()


async def _register_user(client: AsyncClient, email: str) -> dict[str, str]:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SecurePass123!", "full_name": "Worker Tester"},
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['tokens']['access_token']}"}


async def test_celery_task_processes_pdf_idempotently_and_reprocesses(worker_client) -> None:
    client, dispatched, _ = worker_client
    headers = await _register_user(client, "worker@example.com")

    pdf_bytes = _make_pdf(
        [
            "Architecture Overview\n" + ("FastAPI modular monolith with PostgreSQL. " * 25),
            "Retrieval Engine\n" + ("Hybrid search combines vector and full text ranking. " * 25),
        ]
    )
    upload = await client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("architecture.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload.status_code == 202, upload.text
    assert len(dispatched) == 1
    doc_id, job_id = dispatched[0]

    # Execute Celery task synchronously via .apply() (simulating worker consumption)
    result = document_tasks.process_document_task.apply(args=[str(doc_id), str(job_id)]).get()
    assert result["status"] == "completed"
    assert int(result["chunk_count"]) >= 1

    # Verify status & chunk endpoints
    status_res = await client.get(f"/api/v1/documents/{doc_id}/status", headers=headers)
    assert status_res.status_code == 200
    status_body = status_res.json()
    assert status_body["processing_status"] == "completed"
    assert status_body["page_count"] == 2
    assert status_body["chunk_count"] == int(result["chunk_count"])
    assert status_body["latest_job"]["status"] == "completed"
    assert status_body["latest_job"]["progress_pct"] == 100
    assert status_body["latest_job"]["attempt_count"] == 1

    chunks_res = await client.get(f"/api/v1/documents/{doc_id}/chunks", headers=headers)
    assert chunks_res.status_code == 200
    chunks_body = chunks_res.json()
    assert chunks_body["total"] == int(result["chunk_count"])
    assert chunks_body["items"][0]["page_number"] == 1
    assert chunks_body["items"][-1]["page_end"] == 2

    # Idempotency: re-running same job is a safe no-op without duplicating chunks
    idempotent_res = document_tasks.execute_document_processing(
        document_id=doc_id,
        job_id=job_id,
    )
    assert idempotent_res["status"] == "already_completed"

    # Reprocess creates a new job and cleanly replaces chunks
    reprocess_res = await client.post(f"/api/v1/documents/{doc_id}/reprocess", headers=headers)
    assert reprocess_res.status_code == 202
    reprocess_job_id = uuid.UUID(reprocess_res.json()["id"])
    assert reprocess_res.json()["job_type"] == "reprocess"

    re_result = document_tasks.process_document_task.apply(
        args=[str(doc_id), str(reprocess_job_id)]
    ).get()
    assert re_result["status"] == "completed"

    chunks_after = await client.get(f"/api/v1/documents/{doc_id}/chunks", headers=headers)
    assert chunks_after.json()["total"] == int(re_result["chunk_count"])

    # List jobs endpoint
    jobs_res = await client.get("/api/v1/jobs", headers=headers)
    assert jobs_res.status_code == 200
    assert jobs_res.json()["total"] == 2


async def test_permanent_failure_transient_retry_and_cross_user_isolation(
    worker_client, monkeypatch
) -> None:
    client, dispatched, _ = worker_client
    headers_a = await _register_user(client, "proca@example.com")
    headers_b = await _register_user(client, "procb@example.com")

    # 1. Scanned / empty-text PDF triggers permanent failure without retries
    scanned_pdf = _make_pdf(["", ""])
    up_bad = await client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("scanned.pdf", scanned_pdf, "application/pdf")},
    )
    assert up_bad.status_code == 202
    bad_doc_id, bad_job_id = dispatched[0]

    fail_res = document_tasks.process_document_task.apply(
        args=[str(bad_doc_id), str(bad_job_id)]
    ).get()
    assert fail_res == {"status": "failed", "error_code": "SCANNED_PDF_NO_TEXT"}

    status_bad = await client.get(f"/api/v1/documents/{bad_doc_id}/status", headers=headers_a)
    assert status_bad.status_code == 200
    assert status_bad.json()["processing_status"] == "failed"
    assert status_bad.json()["latest_job"]["error_code"] == "SCANNED_PDF_NO_TEXT"
    assert status_bad.json()["latest_job"]["attempt_count"] == 1

    # 2. Cross-user isolation on status, chunks, reprocess, and jobs
    assert (
        await client.get(f"/api/v1/documents/{bad_doc_id}/status", headers=headers_b)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/documents/{bad_doc_id}/chunks", headers=headers_b)
    ).status_code == 404
    assert (
        await client.post(f"/api/v1/documents/{bad_doc_id}/reprocess", headers=headers_b)
    ).status_code == 404
    assert (await client.get(f"/api/v1/jobs/{bad_job_id}", headers=headers_b)).status_code == 404

    # 3. Transient I/O error triggers Celery retry
    up_txt = await client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("retry.txt", b"Valid text content for retry test.", "text/plain")},
    )
    assert up_txt.status_code == 202
    txt_doc_id, txt_job_id = dispatched[1]

    def fail_read(_self, _path: str) -> bytes:
        raise ConnectionError("temporary storage hiccup")

    monkeypatch.setattr(document_tasks.LocalObjectStorage, "read_bytes", fail_read)

    def fake_retry(exc=None, countdown=None):
        raise Retry(exc=exc, when=countdown)

    monkeypatch.setattr(document_tasks.process_document_task, "retry", fake_retry)

    with pytest.raises(Retry):
        document_tasks.process_document_task(str(txt_doc_id), str(txt_job_id))

    job_after_retry = await client.get(f"/api/v1/jobs/{txt_job_id}", headers=headers_a)
    assert job_after_retry.status_code == 200
    assert job_after_retry.json()["status"] == "queued"
    assert job_after_retry.json()["current_stage"] == "retrying"
    assert job_after_retry.json()["error_code"] == "ConnectionError"
