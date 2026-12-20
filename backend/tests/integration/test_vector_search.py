"""Integration tests for real BAAI/bge-small-en-v1.5 embeddings and pgvector retrieval."""

import math
import os
import uuid
from collections.abc import AsyncGenerator

import fitz
import pytest
from app.ai.embeddings import get_embedding_service
from app.api.v1.routes import documents as documents_route
from app.core.config import Settings, get_settings
from app.db.session import dispose_engines, get_async_engine, get_async_session_factory
from app.main import create_app
from app.models.collection import Collection, CollectionDocument
from app.workers.tasks.document_tasks import execute_document_processing
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DB_TESTS") != "1",
    reason="Set RUN_DB_TESTS=1 with PostgreSQL + pgvector running to execute vector search tests.",
)


def _make_pdf(pages: list[str]) -> bytes:
    doc = fitz.open()
    for page_text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), page_text)
    payload = doc.tobytes()
    doc.close()
    return payload


@pytest.fixture
async def vector_client(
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

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, dispatched, test_settings

    app.dependency_overrides.clear()
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE TABLE audit_logs, users RESTART IDENTITY CASCADE"))
    await dispose_engines()
    get_settings.cache_clear()


async def _register(client: AsyncClient, email: str) -> tuple[uuid.UUID, dict[str, str]]:
    res = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "SecurePass123!", "full_name": "Vector Tester"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return uuid.UUID(body["user"]["id"]), {
        "Authorization": f"Bearer {body['tokens']['access_token']}"
    }


async def test_real_bge_embeddings_and_pgvector_cosine_search(vector_client) -> None:
    client, dispatched, settings = vector_client
    user_a_id, headers_a = await _register(client, "veca@example.com")
    _, headers_b = await _register(client, "vecb@example.com")

    embedder = get_embedding_service(settings)

    # Upload 3 domain-distinct documents for User A
    finance_pdf = _make_pdf(
        [
            "Quarterly Revenue Report\nTotal recurring revenue grew 34 percent year-over-year "
            "to $12.4 million with gross margin improving to 78 percent.",
            "Operating Expenses\nCloud infrastructure spending declined by 11 percent after "
            "database consolidation.",
        ]
    )
    tech_md = (
        b"# Vector Indexing Architecture\n\n"
        b"PostgreSQL with pgvector uses Hierarchical Navigable Small World (HNSW) graphs "
        b"to accelerate approximate nearest-neighbor cosine similarity queries across "
        b"dense 384-dimensional embeddings."
    )
    legal_txt = (
        b"Mutual Non-Disclosure Agreement\n\n"
        b"Confidential proprietary materials disclosed between parties must remain protected "
        b"for a period of five years following termination of the agreement."
    )

    up_fin = await client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("q4_finance.pdf", finance_pdf, "application/pdf")},
    )
    up_tech = await client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("hnsw_guide.md", tech_md, "text/markdown")},
    )
    up_legal = await client.post(
        "/api/v1/documents/upload",
        headers=headers_a,
        files={"file": ("nda_terms.txt", legal_txt, "text/plain")},
    )
    assert up_fin.status_code == 202
    assert up_tech.status_code == 202
    assert up_legal.status_code == 202

    fin_doc_id = uuid.UUID(up_fin.json()["documents"][0]["id"])
    tech_doc_id = uuid.UUID(up_tech.json()["documents"][0]["id"])
    legal_doc_id = uuid.UUID(up_legal.json()["documents"][0]["id"])

    # Assign categories to test metadata filters
    await client.patch(
        f"/api/v1/documents/{fin_doc_id}",
        headers=headers_a,
        json={"category": "Finance"},
    )
    await client.patch(
        f"/api/v1/documents/{tech_doc_id}",
        headers=headers_a,
        json={"category": "Engineering"},
    )

    # Upload 1 document for User B with overlapping tech keywords to verify strict isolation
    up_b = await client.post(
        "/api/v1/documents/upload",
        headers=headers_b,
        files={
            "file": (
                "user_b_secret.txt",
                b"User B private notes on HNSW cosine similarity and pgvector indexing.",
                "text/plain",
            )
        },
    )
    assert up_b.status_code == 202
    b_doc_id = uuid.UUID(up_b.json()["documents"][0]["id"])

    # Execute full ingestion pipeline with real BAAI/bge-small-en-v1.5 embeddings
    for doc_id, job_id in dispatched:
        result = execute_document_processing(
            document_id=doc_id,
            job_id=job_id,
            embedding_service=embedder,
        )
        assert result["status"] == "completed"

    # Verify stored vectors in PostgreSQL are 384-d unit vectors
    session_factory = get_async_session_factory()
    async with session_factory() as session:
        rows = (
            await session.execute(
                text(
                    "SELECT vector_dims(embedding), embedding::text "
                    "FROM document_chunks WHERE user_id = :uid"
                ),
                {"uid": user_a_id},
            )
        ).fetchall()
        assert len(rows) >= 3
        import json

        for dims, vec_text in rows:
            assert dims == 384
            vec = json.loads(vec_text)
            norm = math.sqrt(sum(float(x) * float(x) for x in vec))
            assert math.isclose(norm, 1.0, rel_tol=1e-3)

        # Create a collection owned by User A containing only the Finance document
        col = Collection(user_id=user_a_id, name="Board Finance")
        session.add(col)
        await session.flush()
        session.add(CollectionDocument(collection_id=col.id, document_id=fin_doc_id))
        await session.commit()
        col_id = col.id

    # 1. Semantic search: paraphrased query ranks Engineering HNSW doc #1
    sem_res = await client.post(
        "/api/v1/search",
        headers=headers_a,
        json={
            "query": "How does the database speed up nearest-neighbor similarity lookups?",
            "top_k": 5,
        },
    )
    assert sem_res.status_code == 200, sem_res.text
    sem_body = sem_res.json()
    assert sem_body["mode"] == "semantic"
    assert sem_body["total"] >= 3
    top_hit = sem_body["results"][0]
    assert top_hit["document_id"] == str(tech_doc_id)
    assert top_hit["similarity_score"] > 0.5
    assert all(r["document_id"] != str(b_doc_id) for r in sem_body["results"])

    # 2. Semantic query for revenue ranks Finance PDF #1
    fin_res = await client.post(
        "/api/v1/search/semantic",
        headers=headers_a,
        json={"query": "What were the annual recurring revenue and profit margins?", "top_k": 3},
    )
    assert fin_res.status_code == 200
    assert fin_res.json()["results"][0]["document_id"] == str(fin_doc_id)

    # 3. Metadata filters: category, file_extension, collection_id, page_number_min, min_score
    cat_res = await client.post(
        "/api/v1/search",
        headers=headers_a,
        json={"query": "company report", "category": "Finance"},
    )
    assert cat_res.status_code == 200
    assert cat_res.json()["total"] >= 1
    assert all(r["document_id"] == str(fin_doc_id) for r in cat_res.json()["results"])

    ext_res = await client.post(
        "/api/v1/search",
        headers=headers_a,
        json={"query": "confidentiality obligations", "file_extension": "txt"},
    )
    assert ext_res.status_code == 200
    assert ext_res.json()["total"] == 1
    assert ext_res.json()["results"][0]["document_id"] == str(legal_doc_id)

    col_res = await client.post(
        "/api/v1/search",
        headers=headers_a,
        json={"query": "revenue and cloud spending", "collection_id": str(col_id)},
    )
    assert col_res.status_code == 200
    assert all(r["document_id"] == str(fin_doc_id) for r in col_res.json()["results"])

    high_thresh = await client.post(
        "/api/v1/search",
        headers=headers_a,
        json={"query": "HNSW vector search", "min_score": 0.9999},
    )
    assert high_thresh.status_code == 200
    assert high_thresh.json()["total"] == 0

    # 4. Cross-user isolation: User B only sees User B's document, never User A's
    b_res = await client.post(
        "/api/v1/search",
        headers=headers_b,
        json={"query": "PostgreSQL HNSW cosine similarity"},
    )
    assert b_res.status_code == 200
    assert b_res.json()["total"] == 1
    assert b_res.json()["results"][0]["document_id"] == str(b_doc_id)

    # User B passing User A's collection_id gets 404
    b_col_probe = await client.post(
        "/api/v1/search",
        headers=headers_b,
        json={"query": "revenue", "collection_id": str(col_id)},
    )
    assert b_col_probe.status_code == 404

    # User B passing User A's document_ids gets 0 results
    b_doc_probe = await client.post(
        "/api/v1/search",
        headers=headers_b,
        json={"query": "revenue", "document_ids": [str(fin_doc_id)]},
    )
    assert b_doc_probe.status_code == 200
    assert b_doc_probe.json()["total"] == 0
