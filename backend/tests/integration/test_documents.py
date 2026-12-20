"""Integration tests for document uploads, management, download security, and isolation."""

import io
import os
import zipfile
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from app.core.config import Settings, get_settings
from app.db.session import dispose_engines, get_async_engine, get_async_session_factory
from app.main import create_app
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with PostgreSQL running to execute DB integration tests.",
)


def _make_docx(text_body: str = "Quarterly architecture review") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", f"<w:document>{text_body}</w:document>")
    return buf.getvalue()


@pytest.fixture
async def doc_client(
    test_settings: Settings,
) -> AsyncGenerator[tuple[AsyncClient, Path], None]:
    """Provide an AsyncClient wired to live PostgreSQL and isolated upload storage."""
    os.environ["POSTGRES_HOST"] = test_settings.postgres_host
    os.environ["POSTGRES_PORT"] = str(test_settings.postgres_port)
    os.environ["POSTGRES_DB"] = test_settings.postgres_db
    os.environ["POSTGRES_USER"] = test_settings.postgres_user
    os.environ["POSTGRES_PASSWORD"] = test_settings.postgres_password
    get_settings.cache_clear()
    await dispose_engines()

    engine = get_async_engine()
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE audit_logs, users RESTART IDENTITY CASCADE"))

    app = create_app(settings=test_settings)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, test_settings.upload_storage_dir

    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE audit_logs, users RESTART IDENTITY CASCADE"))
    await dispose_engines()
    get_settings.cache_clear()


async def _register_and_get_token(client: AsyncClient, email: str) -> str:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SecurePass123!", "full_name": "Doc Tester"},
    )
    assert res.status_code == 201, res.text
    return str(res.json()["tokens"]["access_token"])


async def test_upload_all_supported_types_list_rename_download_and_delete(doc_client) -> None:
    client, storage_dir = doc_client
    token = await _register_and_get_token(client, "owner@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    pdf_bytes = b"%PDF-1.7\n1 0 obj\n<< /Title (Vault) >>\nendobj\n"
    docx_bytes = _make_docx()
    txt_bytes = b"Plain text knowledge note."
    md_bytes = b"# Architecture\n\nModular monolith notes."

    # Single upload with custom title
    single_res = await client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"title": "Q4 Architecture PDF"},
        files={"file": ("arch.pdf", pdf_bytes, "application/pdf")},
    )
    assert single_res.status_code == 202, single_res.text
    single_body = single_res.json()
    assert len(single_body["documents"]) == 1
    assert single_body["errors"] == []
    pdf_doc = single_body["documents"][0]
    assert pdf_doc["title"] == "Q4 Architecture PDF"
    assert pdf_doc["file_extension"] == "pdf"
    assert pdf_doc["processing_status"] == "pending"
    assert "storage_path" not in pdf_doc

    # Multi-file upload (DOCX, TXT, MD + 1 invalid spoofed PDF)
    multi_res = await client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files=[
            (
                "files",
                (
                    "spec.docx",
                    docx_bytes,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ),
            ),
            ("files", ("notes.txt", txt_bytes, "text/plain")),
            ("files", ("readme.md", md_bytes, "text/markdown")),
            ("files", ("malware.pdf", b"MZ-not-a-pdf", "application/pdf")),
        ],
    )
    assert multi_res.status_code == 202, multi_res.text
    multi_body = multi_res.json()
    assert len(multi_body["documents"]) == 3
    assert len(multi_body["errors"]) == 1
    assert multi_body["errors"][0]["filename"] == "malware.pdf"
    assert multi_body["errors"][0]["code"] == "INVALID_FILE_SIGNATURE"

    # Verify DB records (documents + processing_jobs + audit_logs)
    session_factory = get_async_session_factory()
    async with session_factory() as session:
        job_count = (
            await session.execute(text("SELECT COUNT(*) FROM processing_jobs"))
        ).scalar_one()
        assert job_count == 4

    # List & filter documents
    list_all = await client.get("/api/v1/documents", headers=headers)
    assert list_all.status_code == 200
    assert list_all.json()["total"] == 4

    list_md = await client.get("/api/v1/documents?file_extension=md", headers=headers)
    assert list_md.status_code == 200
    assert list_md.json()["total"] == 1
    md_doc_id = list_md.json()["items"][0]["id"]

    # Details & Rename
    detail = await client.get(f"/api/v1/documents/{md_doc_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["original_filename"] == "readme.md"

    renamed = await client.patch(
        f"/api/v1/documents/{md_doc_id}",
        headers=headers,
        json={"title": "System Architecture Notes", "category": "Technical", "tags": ["rag", "AI"]},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "System Architecture Notes"
    assert renamed.json()["category"] == "Technical"
    assert renamed.json()["tags"] == ["rag", "AI"]

    # Secure Download with attachment headers
    dl = await client.get(f"/api/v1/documents/{pdf_doc['id']}/download", headers=headers)
    assert dl.status_code == 200
    assert dl.content == pdf_bytes
    assert dl.headers["content-disposition"] == 'attachment; filename="arch.pdf"'
    assert dl.headers["x-content-type-options"] == "nosniff"
    assert dl.headers["cache-control"] == "no-store"

    # Delete removes DB record and stored file
    async with session_factory() as session:
        stored_rel = (
            await session.execute(
                text("SELECT storage_path FROM documents WHERE id = :did"),
                {"did": pdf_doc["id"]},
            )
        ).scalar_one()
    stored_file = storage_dir / stored_rel
    assert stored_file.is_file()

    deleted = await client.delete(f"/api/v1/documents/{pdf_doc['id']}", headers=headers)
    assert deleted.status_code == 204
    assert not stored_file.exists()

    after_del = await client.get(f"/api/v1/documents/{pdf_doc['id']}", headers=headers)
    assert after_del.status_code == 404


async def test_files_not_publicly_exposed_and_cross_user_isolated(doc_client) -> None:
    client, _ = doc_client
    token_a = await _register_and_get_token(client, "usera@example.com")
    token_b = await _register_and_get_token(client, "userb@example.com")

    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    upload = await client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("private.txt", b"User A secret memo", "text/plain")},
    )
    assert upload.status_code == 202
    doc_a_id = upload.json()["documents"][0]["id"]

    # Retrieve internal storage_path directly from DB to verify no public HTTP path serves it
    session_factory = get_async_session_factory()
    async with session_factory() as session:
        storage_path = (
            await session.execute(
                text("SELECT storage_path FROM documents WHERE id = :did"),
                {"did": doc_a_id},
            )
        ).scalar_one()

    for public_probe in (
        f"/storage/uploads/{storage_path}",
        f"/uploads/{storage_path}",
        f"/static/{storage_path}",
        f"/{storage_path}",
    ):
        probe_res = await client.get(public_probe)
        assert probe_res.status_code == 404

    # Unauthenticated download/list/view blocked
    assert (await client.get("/api/v1/documents")).status_code == 401
    assert (await client.get(f"/api/v1/documents/{doc_a_id}/download")).status_code == 401

    # Cross-user isolation: User B gets empty list and 404 on User A's document
    list_b = await client.get("/api/v1/documents", headers=headers_b)
    assert list_b.status_code == 200
    assert list_b.json()["total"] == 0

    assert (await client.get(f"/api/v1/documents/{doc_a_id}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/documents/{doc_a_id}",
            headers=headers_b,
            json={"title": "Hijacked"},
        )
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/documents/{doc_a_id}/download", headers=headers_b)
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/documents/{doc_a_id}", headers=headers_b)
    ).status_code == 404

    # User A's document still intact
    still_a = await client.get(f"/api/v1/documents/{doc_a_id}", headers=headers_a)
    assert still_a.status_code == 200
    assert still_a.json()["title"] == "private"


async def test_single_invalid_upload_returns_422_or_413(doc_client) -> None:
    client, _ = doc_client
    token = await _register_and_get_token(client, "val@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    bad_ext = await client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"file": ("payload.html", b"<h1>xss</h1>", "text/html")},
    )
    assert bad_ext.status_code == 422
    assert bad_ext.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"
