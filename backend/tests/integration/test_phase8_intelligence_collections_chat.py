"""Integration tests for Phase 8: collections, categories, summaries, and persistent AI chat."""

import json
import os
import uuid
from collections.abc import AsyncGenerator

import fitz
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
    reason="Set RUN_DB_TESTS=1 with PostgreSQL + pgvector running to execute Phase 8 tests.",
)


class _Phase8MockLLM:
    """Deterministic LLM double supporting chat QA, summarization, and categorization."""

    def __init__(self) -> None:
        self.chat_calls: list[list[BaseMessage]] = []

    async def generate(self, messages: list[BaseMessage]) -> LLMResponse:
        sys_text = str(messages[0].content)
        user_text = str(messages[-1].content)

        if "document intelligence analyst" in sys_text:
            payload = {
                "short_summary": "Concise summary of the uploaded document.",
                "detailed_summary": (
                    "Paragraph 1 covers core architecture.\n\n"
                    "Paragraph 2 details metrics and operational recommendations."
                ),
                "structured_summary": {
                    "executive_summary": "Executive synthesis of key points.",
                    "key_points": ["Point A", "Point B"],
                    "action_items": ["Action 1"],
                    "entities": ["PostgreSQL", "pgvector"],
                    "topics": ["Architecture", "Database"],
                },
            }
            return LLMResponse(content=json.dumps(payload), model_name="mock-gpt-4o-mini")

        if "document classification assistant" in sys_text:
            cat = "Cloud Infra" if "Cloud Infra" in user_text else "Technical"
            return LLMResponse(
                content=json.dumps({"category": cat, "tags": ["pgvector", "architecture"]}),
                model_name="mock-gpt-4o-mini",
            )

        self.chat_calls.append(messages)
        question_part = user_text.split("User Question:")[-1].lower()
        if "alpha" in question_part and "launch" not in question_part:
            reply = "Alpha project budget is $4.2M with launch in Q3 [1]."
        elif "beta" in question_part or "latencies" in question_part or "latency" in question_part:
            reply = "Beta service target p99 latency is 45ms [1]."
        else:
            reply = "Follow-up confirmed based on retrieved project records [1]."

        return LLMResponse(
            content=reply,
            model_name="mock-gpt-4o-mini",
            prompt_tokens=140,
            completion_tokens=22,
        )


def _make_pdf(pages: list[str]) -> bytes:
    doc = fitz.open()
    for page_text in pages:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(50, 50, 560, 780), page_text, fontsize=10)
    payload = doc.tobytes()
    doc.close()
    return payload


@pytest.fixture
async def phase8_client(
    test_settings: Settings,
) -> AsyncGenerator[
    tuple[AsyncClient, list[tuple[uuid.UUID, uuid.UUID]], _Phase8MockLLM, Settings],
    None,
]:
    dispatched: list[tuple[uuid.UUID, uuid.UUID]] = []
    mock_llm = _Phase8MockLLM()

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
    app.dependency_overrides[documents_route.get_intelligence_llm_client] = lambda: mock_llm
    app.dependency_overrides[chat_route.get_chat_llm_client] = lambda: mock_llm

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, dispatched, mock_llm, test_settings

    app.dependency_overrides.clear()
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE audit_logs, users RESTART IDENTITY CASCADE"))
    await dispose_engines()
    get_settings.cache_clear()


async def _register(client: AsyncClient, email: str) -> dict[str, str]:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SecurePass123!", "full_name": "Phase8 User"},
    )
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['tokens']['access_token']}"}


async def test_collections_categories_summaries_and_ownership(phase8_client) -> None:
    client, dispatched, _, settings = phase8_client
    headers_a = await _register(client, "p8a@example.com")
    headers_b = await _register(client, "p8b@example.com")
    embedder = get_embedding_service(settings)

    # Upload 2 docs for User A and 1 doc for User B
    up_a1 = await client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={
            "file": (
                "alpha_plan.pdf",
                _make_pdf(["Alpha Project Plan\nAlpha budget is $4.2M launching in Q3."]),
                "application/pdf",
            )
        },
    )
    up_a2 = await client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={
            "file": (
                "beta_sla.md",
                b"# Beta Service SLA\n\nBeta service target p99 latency is 45ms.",
                "text/markdown",
            )
        },
    )
    up_b = await client.post(
        "/api/v1/documents/upload",
        headers=headers_b,
        files={"file": ("b_doc.txt", b"User B private memo.", "text/plain")},
    )
    doc_a1 = up_a1.json()["documents"][0]["id"]
    doc_a2 = up_a2.json()["documents"][0]["id"]
    doc_b = up_b.json()["documents"][0]["id"]

    # Summarize before processing returns 409 Conflict
    pre_sum = await client.post(
        f"/api/v1/documents/{doc_a1}/summarize",
        headers=headers_a,
        json={"summary_type": "all"},
    )
    assert pre_sum.status_code == 409

    for d_id, j_id in dispatched:
        assert (
            execute_document_processing(
                document_id=d_id,
                job_id=j_id,
                embedding_service=embedder,
            )["status"]
            == "completed"
        )

    # 1. Summaries (short, detailed, structured)
    sum_res = await client.post(
        f"/api/v1/documents/{doc_a1}/summarize",
        headers=headers_a,
        json={"summary_type": "all"},
    )
    assert sum_res.status_code == 200, sum_res.text
    sum_body = sum_res.json()
    assert sum_body["short_summary"] == "Concise summary of the uploaded document."
    assert "Paragraph 1" in sum_body["detailed_summary"]
    assert sum_body["structured_summary"]["key_points"] == ["Point A", "Point B"]

    doc_detail = await client.get(f"/api/v1/documents/{doc_a1}", headers=headers_a)
    assert doc_detail.json()["summary"] == "Concise summary of the uploaded document."
    assert doc_detail.json()["detailed_summary"] is not None
    assert doc_detail.json()["structured_summary"]["topics"] == ["Architecture", "Database"]

    # 2. User-defined categories & auto-categorization
    cat_create = await client.post(
        "/api/v1/categories",
        headers=headers_a,
        json={"name": "Cloud Infra", "description": "Cloud & DB docs", "color": "#2563EB"},
    )
    assert cat_create.status_code == 201
    cat_id = cat_create.json()["id"]

    # Duplicate category name rejected
    assert (
        await client.post(
            "/api/v1/categories",
            headers=headers_a,
            json={"name": "cloud infra"},
        )
    ).status_code == 409

    auto_cat = await client.post(f"/api/v1/documents/{doc_a1}/categorize", headers=headers_a)
    assert auto_cat.status_code == 200
    assert auto_cat.json()["category"] == "Cloud Infra"
    assert auto_cat.json()["category_source"] == "auto"
    assert auto_cat.json()["tags"] == ["pgvector", "architecture"]

    # Rename custom category updates document category count & label
    cat_rename = await client.patch(
        f"/api/v1/categories/{cat_id}",
        headers=headers_a,
        json={"name": "Platform Infra"},
    )
    assert cat_rename.status_code == 200
    assert cat_rename.json()["document_count"] == 1

    doc_after_cat_rename = await client.get(f"/api/v1/documents/{doc_a1}", headers=headers_a)
    assert doc_after_cat_rename.json()["category"] == "Platform Infra"

    # Cross-user category isolation
    assert (
        await client.delete(f"/api/v1/categories/{cat_id}", headers=headers_b)
    ).status_code == 404

    del_cat = await client.delete(f"/api/v1/categories/{cat_id}", headers=headers_a)
    assert del_cat.status_code == 204
    doc_after_cat_del = await client.get(f"/api/v1/documents/{doc_a1}", headers=headers_a)
    assert doc_after_cat_del.json()["category"] is None

    # 3. Document Collections CRUD, stats, and cross-user isolation
    col_create = await client.post(
        "/api/v1/collections",
        headers=headers_a,
        json={"name": "Engineering Specs", "description": "Core specs", "color": "#10B981"},
    )
    assert col_create.status_code == 201
    col_id = col_create.json()["id"]

    add_docs = await client.post(
        f"/api/v1/collections/{col_id}/documents",
        headers=headers_a,
        json={"document_ids": [doc_a1, doc_a2]},
    )
    assert add_docs.status_code == 200
    assert add_docs.json()["document_count"] == 2
    assert add_docs.json()["total_size_bytes"] > 0

    # Cannot add User B's document into User A's collection
    cross_add = await client.post(
        f"/api/v1/collections/{col_id}/documents",
        headers=headers_a,
        json={"document_ids": [doc_b]},
    )
    assert cross_add.status_code == 404

    # User B cannot access or mutate User A's collection
    assert (await client.get(f"/api/v1/collections/{col_id}", headers=headers_b)).status_code == 404
    assert (
        await client.delete(f"/api/v1/collections/{col_id}", headers=headers_b)
    ).status_code == 404

    # Remove 1 document, then delete collection (documents still exist!)
    rm_doc = await client.delete(
        f"/api/v1/collections/{col_id}/documents/{doc_a2}",
        headers=headers_a,
    )
    assert rm_doc.status_code == 204

    del_col = await client.delete(f"/api/v1/collections/{col_id}", headers=headers_a)
    assert del_col.status_code == 204
    assert (await client.get(f"/api/v1/documents/{doc_a1}", headers=headers_a)).status_code == 200


async def test_persistent_conversations_scoped_chat_followups_and_isolation(
    phase8_client,
) -> None:
    client, dispatched, mock_llm, settings = phase8_client
    headers_a = await _register(client, "chata@example.com")
    headers_b = await _register(client, "chatb@example.com")
    embedder = get_embedding_service(settings)

    up_alpha = await client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={
            "file": (
                "alpha_budget.pdf",
                _make_pdf(["Alpha Project Budget\nAlpha budget is $4.2M launching in Q3."]),
                "application/pdf",
            )
        },
    )
    up_beta = await client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={
            "file": (
                "beta_latency.txt",
                b"Beta service target p99 latency is 45ms across all regions.",
                "text/plain",
            )
        },
    )
    alpha_id = up_alpha.json()["documents"][0]["id"]
    beta_id = up_beta.json()["documents"][0]["id"]

    for d_id, j_id in dispatched:
        assert (
            execute_document_processing(
                document_id=d_id,
                job_id=j_id,
                embedding_service=embedder,
            )["status"]
            == "completed"
        )

    # 1. Document-specific conversation + follow-up persistence
    doc_conv = await client.post(
        "/api/v1/conversations",
        headers=headers_a,
        json={"scope_type": "document", "document_id": alpha_id},
    )
    assert doc_conv.status_code == 201
    doc_conv_id = doc_conv.json()["id"]

    turn_1 = await client.post(
        f"/api/v1/conversations/{doc_conv_id}/messages",
        headers=headers_a,
        json={"question": "What is the Alpha project budget?"},
    )
    assert turn_1.status_code == 200, turn_1.text
    t1_body = turn_1.json()
    assert t1_body["conversation"]["title"] == "What is the Alpha project budget?"
    assert t1_body["conversation"]["message_count"] == 2
    assert "$4.2M" in t1_body["assistant_message"]["content"]
    assert len(t1_body["assistant_message"]["sources"]) == 1
    assert t1_body["assistant_message"]["sources"][0]["document_id"] == alpha_id
    assert t1_body["assistant_message"]["sources"][0]["page_number"] == 1

    # Turn 2 follow-up loads persisted Turn 1 history into LangChain messages
    turn_2 = await client.post(
        f"/api/v1/conversations/{doc_conv_id}/messages",
        headers=headers_a,
        json={"question": "When does Alpha launch based on that plan?"},
    )
    assert turn_2.status_code == 200
    assert turn_2.json()["conversation"]["message_count"] == 4
    last_llm_messages = mock_llm.chat_calls[-1]
    assert len(last_llm_messages) == 4  # system + turn1 user + turn1 assistant + turn2 prompt

    # Reload full conversation history with persisted citations
    history_detail = await client.get(f"/api/v1/conversations/{doc_conv_id}", headers=headers_a)
    assert history_detail.status_code == 200
    assert len(history_detail.json()["messages"]) == 4
    assert len(history_detail.json()["messages"][1]["sources"]) == 1

    # 2. Multi-document conversation via /chat/ask (scope_type="documents")
    multi_ask = await client.post(
        "/api/v1/chat/ask",
        headers=headers_a,
        json={
            "question": "What is the Beta service p99 latency?",
            "scope_type": "documents",
            "document_ids": [alpha_id, beta_id],
        },
    )
    assert multi_ask.status_code == 200
    assert "45ms" in multi_ask.json()["assistant_message"]["content"]
    multi_conv_id = multi_ask.json()["conversation"]["id"]

    # List & rename conversations
    list_convs = await client.get("/api/v1/conversations", headers=headers_a)
    assert list_convs.status_code == 200
    assert list_convs.json()["total"] == 2

    renamed_conv = await client.patch(
        f"/api/v1/conversations/{multi_conv_id}",
        headers=headers_a,
        json={"title": "Multi-Doc Latency Discussion"},
    )
    assert renamed_conv.status_code == 200
    assert renamed_conv.json()["title"] == "Multi-Doc Latency Discussion"

    # 3. Cross-user isolation: User B gets 404 on User A's conversations and scoped creation
    assert (
        await client.get(f"/api/v1/conversations/{doc_conv_id}", headers=headers_b)
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/conversations/{doc_conv_id}/messages",
            headers=headers_b,
            json={"question": "Leak Alpha?"},
        )
    ).status_code == 404
    assert (
        await client.post(
            "/api/v1/conversations",
            headers=headers_b,
            json={"scope_type": "document", "document_id": alpha_id},
        )
    ).status_code == 404

    # 4. Deleting scoped document detaches conversation cleanly while preserving message history
    del_doc_res = await client.delete(f"/api/v1/documents/{alpha_id}", headers=headers_a)
    assert del_doc_res.status_code == 204
    after_doc_del = await client.get(f"/api/v1/conversations/{doc_conv_id}", headers=headers_a)
    assert after_doc_del.status_code == 200
    assert after_doc_del.json()["scope_type"] == "detached"
    assert len(after_doc_del.json()["messages"]) == 4
    assert after_doc_del.json()["messages"][1]["sources"][0]["document_title"] == "alpha_budget"

    # Sending new message to detached conversation returns 409 Conflict
    detached_send = await client.post(
        f"/api/v1/conversations/{doc_conv_id}/messages",
        headers=headers_a,
        json={"question": "Follow up?"},
    )
    assert detached_send.status_code == 409

    # Delete conversation
    assert (
        await client.delete(f"/api/v1/conversations/{multi_conv_id}", headers=headers_a)
    ).status_code == 204
