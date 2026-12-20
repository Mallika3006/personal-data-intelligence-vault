"""Live E2E FastAPI server entrypoint for Playwright browser tests.

Runs real PostgreSQL + pgvector + BAAI/bge-small-en-v1.5 ingestion in a background
worker thread and uses OpenAI when configured or a deterministic grounded LLM double
when OPENAI_API_KEY is unset.
"""

import json
import os
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import uvicorn
from app.ai.embeddings import get_embedding_service
from app.ai.llm import LLMResponse
from app.api.v1.routes import chat as chat_route
from app.api.v1.routes import documents as documents_route
from app.api.v1.routes import rag as rag_route
from app.core.config import get_settings
from app.main import create_app
from app.workers.tasks.document_tasks import execute_document_processing
from langchain_core.messages import BaseMessage


class _E2EGroundedLLM:
    """Deterministic grounded LLM adapter for offline/CI Playwright E2E runs."""

    async def generate(self, messages: list[BaseMessage]) -> LLMResponse:
        system_text = str(messages[0].content) if messages else ""
        user_text = str(messages[-1].content) if messages else ""

        if "structured JSON" in system_text or "executive_summary" in system_text:
            payload = {
                "short_summary": (
                    "This document describes the modular monolith architecture with PostgreSQL."
                ),
                "detailed_summary": (
                    "The architecture integrates FastAPI, Celery/Redis ingestion, "
                    "384-d BAAI/bge-small-en-v1.5 embeddings stored in PostgreSQL pgvector, "
                    "and grounded hybrid search with verified source citations."
                ),
                "structured_summary": {
                    "executive_summary": (
                        "Modular monolith AI knowledge platform using FastAPI and pgvector."
                    ),
                    "key_points": [
                        "FastAPI backend with strict user-level data isolation",
                        "384-d BGE embeddings persisted in PostgreSQL pgvector",
                    ],
                    "action_items": ["Verify HNSW indexing and hybrid search relevance"],
                    "entities": ["FastAPI", "PostgreSQL", "pgvector", "BAAI/bge-small-en-v1.5"],
                    "topics": ["RAG", "Vector Search", "Security"],
                },
            }
            content = json.dumps(payload)
        elif '"category"' in system_text or "categorize" in system_text.lower():
            content = json.dumps(
                {
                    "category": "Technical",
                    "tags": ["architecture", "pgvector", "rag"],
                }
            )
        else:
            snippet_match = re.search(
                r'<context_chunk id="1"[^>]*>\s*(.*?)\s*</context_chunk>',
                user_text,
                re.DOTALL,
            )
            excerpt = (
                snippet_match.group(1).strip().splitlines()[0][:180]
                if snippet_match
                else "the indexed knowledge base documents"
            )
            content = (
                f"Based on your uploaded documentation ({excerpt}), "
                "the vault stores 384-dimensional embeddings in PostgreSQL with pgvector "
                "and retrieves evidence using hybrid search [1]."
            )

        return LLMResponse(
            content=content,
            model_name="e2e-grounded-llm",
            prompt_tokens=140,
            completion_tokens=32,
        )


def build_e2e_app():
    settings = get_settings()
    app = create_app(settings=settings)
    executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="e2e-ingest")
    embed_lock = threading.Lock()

    def dispatch_inline(document_id: uuid.UUID, job_id: uuid.UUID) -> str:
        task_id = f"e2e-task-{job_id}"

        def _run() -> None:
            with embed_lock:
                embedder = get_embedding_service(settings=settings)
            execute_document_processing(
                document_id=document_id,
                job_id=job_id,
                embedding_service=embedder,
            )

        executor.submit(_run)
        return task_id

    app.dependency_overrides[documents_route.get_task_dispatcher] = lambda: dispatch_inline

    api_key = settings.openai_api_key.strip()
    if not api_key or api_key.startswith("sk-replace-"):
        fake_llm = _E2EGroundedLLM()
        app.dependency_overrides[rag_route.get_rag_llm_client] = lambda: fake_llm
        app.dependency_overrides[chat_route.get_chat_llm_client] = lambda: fake_llm
        app.dependency_overrides[documents_route.get_intelligence_llm_client] = lambda: fake_llm

    return app


app = build_e2e_app()


if __name__ == "__main__":
    port = int(os.getenv("E2E_BACKEND_PORT", "8000"))
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
