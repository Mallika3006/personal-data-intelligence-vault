# Dependencies & Environment Documentation

## 1. Verified Local Toolchain Baseline (Phase 1 Inspection)

Observed in the current Windows workspace during Phase 1:

| Tool | Observed Version / Status | Notes |
| --- | --- | --- |
| OS | Windows | PowerShell 5.1 (`npm.ps1` blocked by execution policy; use `npm.cmd`) |
| Python | `3.13.2` | Meets `Python 3.12+` requirement |
| Node.js | `v24.22.0` | Meets modern Vite/React/Playwright requirements |
| npm | `11.19.1` (via `npm.cmd`) | Use `npm.cmd` in PowerShell |
| Git | `2.45.1.windows.1` | Workspace not yet initialized with `git init` |
| Docker | `29.10.1` | Installed; `docker compose` subcommand failed inside restricted sandbox (`Access is denied` on `.docker/config.json`) — verify Docker Desktop & Compose plugin in Phase 2/16 |

---

## 2. Backend Dependencies (Python 3.12+)

Managed in `backend/pyproject.toml` inside a dedicated `.venv` virtual environment:

### Core Web & Persistence
- `fastapi` — REST API framework & OpenAPI schema generation
- `uvicorn[standard]` — ASGI server
- `sqlalchemy[asyncio]>=2.0` — SQLAlchemy 2.0 ORM & async/sync engines
- `asyncpg` — High-performance async PostgreSQL driver for FastAPI
- `psycopg[binary]` — Sync PostgreSQL driver for Alembic & Celery workers
- `alembic` — Database schema migrations
- `pgvector` — SQLAlchemy `Vector` type support
- `pydantic>=2.0`, `pydantic-settings`, `email-validator` — Validation & typed settings

### Security & File Handling
- `argon2-cffi` — Argon2id password hashing
- `pyjwt` — JWT encoding/decoding (`HS256`)
- `python-multipart` — Streaming multipart file uploads
- `python-magic` / `filetype` — Magic-byte file signature inspection (using pure-Python `filetype` to avoid Windows `libmagic` DLL issues, paired with strict header/MIME checks)

### Document Processing & AI / RAG
- `pymupdf` (`fitz`) — Fast PDF text & page-level extraction
- `python-docx` — DOCX paragraph/table/heading extraction
- `langchain-text-splitters` / `langchain-core` — Token-aware recursive chunking & prompt structures
- `tiktoken` — Token counting for ~700-token / 100-token overlap chunking
- `sentence-transformers` — Local `BAAI/bge-small-en-v1.5` embedding inference
- `torch` (CPU wheel on local dev unless CUDA available) — Backend for Sentence Transformers
- `openai` — Official OpenAI API SDK for grounded RAG QA, summarization, and categorization

### Background Processing & Caching
- `celery` — Distributed task queue
- `redis` — Redis client (Celery broker/backend & rate limiting/readiness)

### Testing & Code Quality (Dev)
- `pytest`, `pytest-asyncio`, `httpx` — Unit & FastAPI integration testing
- `pytest-cov` — Coverage reporting
- `ruff` — Linting & formatting

---

## 3. Frontend Dependencies (Node / TypeScript)

Managed in `frontend/package.json`:

### Runtime
- `react`, `react-dom`
- `react-router-dom` — Client-side routing across all 12 SaaS pages
- `axios` — HTTP client with JWT attach + automatic refresh-token retry interceptor
- `lucide-react` — Crisp SaaS iconography
- `recharts` — Responsive SVG analytics charts (library lightweight & React-native)
- `react-hot-toast` (or custom Tailwind ToastContext) — User notifications

### Build & Styling
- `typescript`
- `vite`, `@vitejs/plugin-react`
- `tailwindcss`, `@tailwindcss/vite` (or PostCSS Tailwind v3/v4)

### Testing
- `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `jsdom` — Component & hook unit tests
- `@playwright/test` — End-to-end browser tests

---

## 4. External / Containerized Services

| Service | Image / Version | Purpose |
| --- | --- | --- |
| PostgreSQL + pgvector | `pgvector/pgvector:pg16` | Relational storage, `vector(384)` HNSW search, GIN full-text search |
| Redis | `redis:7-alpine` | Celery message broker, result backend, rate-limit counters |
| OpenAI API | External HTTPS (`api.openai.com`) | Grounded RAG completion, summaries, categorization (`OPENAI_API_KEY` required for live LLM calls; mocked in automated tests) |

---

## 5. Environment Variables Reference

All variables are templated in root `.env.example`:

- **App & Security:** `APP_NAME`, `APP_ENV`, `DEBUG`, `SECRET_KEY`, `CORS_ORIGINS`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`, `REFRESH_TOKEN_EXPIRE_DAYS`
- **Database:** `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `DATABASE_URL`, `DATABASE_URL_SYNC`
- **Redis & Celery:** `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`
- **Uploads:** `MAX_UPLOAD_SIZE_MB`, `ALLOWED_UPLOAD_EXTENSIONS`, `UPLOAD_STORAGE_DIR`
- **AI / RAG:** `EMBEDDING_MODEL_NAME`, `EMBEDDING_DIMENSION`, `EMBEDDING_DEVICE`, `CHUNK_TARGET_TOKENS`, `CHUNK_OVERLAP_TOKENS`, `OPENAI_API_KEY`, `OPENAI_CHAT_MODEL`, `OPENAI_TEMPERATURE`, `OPENAI_MAX_TOKENS`, `VECTOR_TOP_K`, `KEYWORD_TOP_K`, `HYBRID_TOP_K`, `RERANK_TOP_K`, `RRF_K`
- **Frontend:** `VITE_API_BASE_URL`
