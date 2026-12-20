"""Integration tests for user-scoped PostgreSQL analytics endpoints."""

import os
import uuid
from collections.abc import AsyncGenerator

import pytest
from app.ai.embeddings import get_embedding_service
from app.ai.llm import LLMResponse
from app.api.v1.routes import chat as chat_route
from app.api.v1.routes import documents as documents_route
from app.core.config import Settings, get_settings
from app.db.session import dispose_engines, get_async_engine
from app.main import create_app
from app.workers.tasks.document_tasks import execute_document_processing
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import BaseMessage
from sqlalchemy import text

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with PostgreSQL running to execute analytics tests.",
)


class _AnalyticsStubLLM:
    async def generate(self, _messages: list[BaseMessage]) -> LLMResponse:
        return LLMResponse(
            content="Budget summary confirmed [1].",
            model_name="mock-gpt-4o-mini",
            prompt_tokens=80,
            completion_tokens=15,
        )


@pytest.fixture
async def analytics_client(
    test_settings: Settings,
) -> AsyncGenerator[tuple[AsyncClient, list[tuple[uuid.UUID, uuid.UUID]], Settings], None]:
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
    app.dependency_overrides[chat_route.get_chat_llm_client] = lambda: _AnalyticsStubLLM()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, dispatched, test_settings

    app.dependency_overrides.clear()
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE audit_logs, users RESTART IDENTITY CASCADE"))
    await dispose_engines()
    get_settings.cache_clear()


async def _register(client: AsyncClient, email: str) -> dict[str, str]:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SecurePass123!", "full_name": "Analytics User"},
    )
    assert res.status_code == 201
    return {"Authorization": f"Bearer {res.json()['tokens']['access_token']}"}


async def test_analytics_overview_activity_top_documents_and_isolation(analytics_client) -> None:
    client, dispatched, settings = analytics_client
    headers_a = await _register(client, "ana_a@example.com")
    headers_b = await _register(client, "ana_b@example.com")
    embedder = get_embedding_service(settings)

    # Empty state check
    empty_ov = await client.get("/api/v1/analytics/overview", headers=headers_a)
    assert empty_ov.status_code == 200
    assert empty_ov.json()["total_documents"] == 0

    up = await client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={
            "file": (
                "budget_notes.md",
                b"# Budget\n\nAnnual infrastructure budget is $2.5M.",
                "text/markdown",
            )
        },
    )
    assert up.status_code == 202
    doc_id = up.json()["documents"][0]["id"]
    for d_id, j_id in dispatched:
        execute_document_processing(document_id=d_id, job_id=j_id, embedding_service=embedder)

    await client.post(
        "/api/v1/collections",
        headers=headers_a,
        json={"name": "Finance Docs"},
    )
    await client.post(
        "/api/v1/chat/ask",
        headers=headers_a,
        json={"question": "What is the annual infrastructure budget?", "scope_type": "all"},
    )

    ov_a = await client.get("/api/v1/analytics/overview", headers=headers_a)
    assert ov_a.status_code == 200
    body_a = ov_a.json()
    assert body_a["total_documents"] == 1
    assert body_a["completed_documents"] == 1
    assert body_a["total_chunks"] >= 1
    assert body_a["total_collections"] == 1
    assert body_a["total_conversations"] == 1
    assert body_a["total_ai_queries"] == 1

    act_a = await client.get("/api/v1/analytics/activity?days=7", headers=headers_a)
    assert act_a.status_code == 200
    assert len(act_a.json()["series"]) == 7
    assert sum(p["uploads"] for p in act_a.json()["series"]) == 1
    assert sum(p["ai_queries"] for p in act_a.json()["series"]) == 1

    top_a = await client.get("/api/v1/analytics/top-documents", headers=headers_a)
    assert top_a.status_code == 200
    assert len(top_a.json()["items"]) == 1
    assert top_a.json()["items"][0]["document_id"] == doc_id
    assert top_a.json()["items"][0]["citation_count"] == 1

    # User B sees strictly isolated zero metrics
    ov_b = await client.get("/api/v1/analytics/overview", headers=headers_b)
    assert ov_b.status_code == 200
    assert ov_b.json()["total_documents"] == 0
    assert ov_b.json()["total_ai_queries"] == 0
    top_b = await client.get("/api/v1/analytics/top-documents", headers=headers_b)
    assert top_b.json()["items"] == []
