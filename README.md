# Personal Data Intelligence Vault

**AI-Powered Personal Document Intelligence and Knowledge Management Platform**

Personal Data Intelligence Vault (PDIV) is a production-oriented **modular monolith** built with **FastAPI**, **PostgreSQL + pgvector**, **Celery + Redis**, **Sentence Transformers (`BAAI/bge-small-en-v1.5`)**, **LangChain**, **OpenAI API**, and **React + TypeScript + Tailwind CSS**. Every user operates inside an isolated knowledge workspace with hybrid vector + full-text retrieval, grounded RAG question answering with page-level citations, persistent multi-turn conversations, document collections, automated categorization, summaries, and live SQL analytics.

---

## Project Objectives

- **Unified Personal Knowledge Workspace**: Centralize PDF, DOCX, TXT, and Markdown documents behind strict per-user tenant isolation.
- **Reliable Asynchronous Processing**: Extract text with page preservation, clean content, split into overlapping ~700-token chunks, and generate 384-dimensional vector embeddings via background Celery workers.
- **High-Precision Hybrid Retrieval**: Combine `pgvector` cosine similarity search with PostgreSQL `tsvector` GIN full-text search using Reciprocal Rank Fusion (RRF) and diversity reranking.
- **Grounded, Defensible AI Answers**: Enforce evidence-only OpenAI RAG synthesis with verified `[n]` inline citations, page references, insufficient-evidence abstention, and prompt-injection escaping.
- **Production Engineering Rigor**: Demonstrate clean modular architecture, database migrations, Argon2id + JWT rotation security, audit logging, comprehensive automated tests, and Dockerized deployment.

---

## Core Capabilities

- **Authentication & Security**: User registration, login, logout, revoke-all sessions, password reset flow, Argon2id hashing, short-lived JWT access tokens, rotating refresh tokens with reuse-detection family revocation, auth rate limiting, security headers (`nosniff`, `DENY`, `no-store` on `/auth/*`, production `HSTS`), and security audit logging.
- **Document Management**: Multi-file upload supporting **PDF, DOCX, TXT, and Markdown**, extension + magic-byte/archive validation, strict non-public UUID object storage, filtering/sorting/pagination, viewing extracted chunks, renaming, secure attachment downloads, deletion, and manual reprocessing.
- **Asynchronous Ingestion Pipeline**: Celery + Redis background workers (`pdiv.ingestion`) executing PyMuPDF / `python-docx` extraction with page preservation, text cleanup, LangChain + `tiktoken` ~700-token / 100-token-overlap chunking, idempotent job state transitions, retries, and failure tracking.
- **Semantic & Hybrid Retrieval**: Local 384-dimensional embeddings via `BAAI/bge-small-en-v1.5` persisted in PostgreSQL `pgvector` with an HNSW cosine index, combined with PostgreSQL `tsvector` GIN full-text search via Reciprocal Rank Fusion (RRF) and MMR-style diversity reranking.
- **Grounded RAG Assistant & Persistent Chat**: Multi-document, single-document, collection-scoped, and user-selected document chats; verified `[n]` inline citations linking back to page ranges; explicit insufficient-evidence abstention; `<context_chunk>` prompt-injection escaping; short/detailed/structured summaries; and automatic + user-defined categorization.
- **SaaS Frontend (12 Pages)**: Login, Registration, Dashboard, My Documents, Document Details, Smart Search, AI Assistant, Chat History, Collections, Analytics (Recharts), Profile & Audit Trail, and Settings — backed exclusively by live PostgreSQL queries with loading, error, empty, and toast states.

---

## Technology Stack

| Layer | Technologies |
| --- | --- |
| Backend | Python 3.12+ (3.13 verified locally), FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic |
| Frontend | React 18, TypeScript (`strict`), Tailwind CSS v4, Axios, React Router v7, Recharts |
| Database | PostgreSQL 16 + `pgvector` (`vector(384)`, HNSW index) + GIN `tsvector` FTS |
| AI & RAG | LangChain (`langchain-openai`, `langchain-text-splitters`), Sentence Transformers (`BAAI/bge-small-en-v1.5`), OpenAI API |
| Async Workers | Celery 5 + Redis 7 |
| Parsing | PyMuPDF (`pymupdf`), `python-docx`, `filetype`, `tiktoken` |
| Security | `PyJWT`, `argon2-cffi`, rate limiting, per-user authorization, private disk storage |
| Testing | Pytest (`unit` + `integration` + RAG benchmark), Vitest + Testing Library, Playwright (Chromium E2E) |
| DevOps | Multi-stage Dockerfiles, Nginx reverse proxy, Docker Compose, GitHub Actions CI/CD |

---

## System Architecture

```mermaid
flowchart LR
    U[Browser / React + TS + Tailwind] -->|HTTP /api/v1| N[Nginx Reverse Proxy]
    N --> API[FastAPI Modular Monolith]
    API -->|JWT + Argon2id + Rate Limit| SEC[Auth & Audit Trail]
    API -->|Files UUID-isolated| FS[(Isolated Object Storage)]
    API -->|ORM / AsyncPG| PG[(PostgreSQL 16 + pgvector + GIN FTS)]
    API -->|Enqueue Ingestion| R[(Redis Broker)]
    R --> W[Celery Worker]
    W -->|PyMuPDF / python-docx| EXT[Extract, Clean & 700-Token Chunk]
    EXT -->|BAAI/bge-small-en-v1.5| PG
    API -->|Hybrid RRF Search & Rerank| PG
    API -->|Sanitized Context + Question| OAI[OpenAI Chat API]
```

---

## Folder Structure

```text
PERSONAL DATA INTELLIGENCE VAULT/
├── .github/workflows/ci.yml        # GitHub Actions CI/CD workflow
├── backend/
│   ├── alembic/                    # Database migrations (pgvector, schemas, indexes)
│   ├── app/
│   │   ├── ai/                     # Embeddings (BAAI/bge-small-en-v1.5) & OpenAI LLM client
│   │   ├── api/v1/routes/          # Versioned FastAPI routes (auth, docs, rag, chat, etc.)
│   │   ├── core/                   # Settings, config, exceptions, structured logging
│   │   ├── db/                     # Async/sync SQLAlchemy engines & health checks
│   │   ├── models/                 # SQLAlchemy ORM tables
│   │   ├── rag/                    # Hybrid retrieval, RRF reranking, prompt safety
│   │   ├── repositories/           # Data access layer enforcing user_id scoping
│   │   ├── schemas/                # Pydantic v2 request/response schemas
│   │   ├── security/               # JWT, Argon2id, rate limits, auth dependencies
│   │   ├── services/               # Business logic services
│   │   ├── workers/                # Celery app & ingestion tasks
│   │   └── main.py                 # FastAPI app factory & middleware
│   ├── storage/uploads/            # Private uploaded files directory (gitignored)
│   ├── tests/                      # Pytest unit, integration & RAG evaluation suites
│   ├── alembic.ini
│   └── pyproject.toml
├── frontend/
│   ├── e2e/                        # Playwright browser end-to-end specs
│   ├── src/
│   │   ├── api/                    # Axios client & typed API wrappers
│   │   ├── components/             # Layout, navigation, badges, toast & UI components
│   │   ├── context/                # Auth & toast React contexts
│   │   ├── pages/                  # 12 SaaS pages (Dashboard, Assistant, Search, etc.)
│   │   ├── test/                   # Vitest setup & component tests
│   │   ├── types/                  # TypeScript API/domain types
│   │   └── utils/                  # Shared formatting & helper utilities
│   ├── package.json
│   ├── playwright.config.ts
│   └── vite.config.ts
├── docs/                           # Architecture, database, RAG, API & deployment docs
├── infra/docker/                   # Multi-stage Dockerfiles & Nginx reverse proxy config
├── .env.example                    # Environment configuration template (no real secrets)
├── docker-compose.yml              # Full stack orchestration (PG, Redis, API, Worker, UI)
└── README.md
```

---

## Installation & Environment Setup

### 1. Clone the Repository

```bash
git clone https://github.com/Mallika3006/personal-data-intelligence-vault.git
cd personal-data-intelligence-vault
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` (never commit `.env` to Git):

```bash
cp .env.example .env
```

Key environment variables to configure in `.env`:

| Variable | Description |
| --- | --- |
| `SECRET_KEY` | 32–64+ character cryptographic secret for JWT signing |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | PostgreSQL database credentials |
| `DATABASE_URL`, `DATABASE_URL_SYNC` | Async (`asyncpg`) and sync (`psycopg`) connection strings |
| `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Redis connections for rate limits, caching, and Celery |
| `OPENAI_API_KEY` | OpenAI API key for summarization & grounded RAG generation |
| `OPENAI_CHAT_MODEL` | Chat completion model (default: `gpt-4o-mini`) |
| `EMBEDDING_MODEL_NAME` | Local Sentence Transformer model (`BAAI/bge-small-en-v1.5`) |
| `CORS_ORIGINS`, `VITE_API_BASE_URL`, `FRONTEND_PORT` | Frontend/backend origin and port settings (`3000` or `5173`) |

---

## Running the Application

### Option A: Docker Compose (Recommended)

1. Ensure Docker Desktop is running and `.env` is configured.
2. Start PostgreSQL (`pgvector`), Redis, Alembic migrations, FastAPI backend, Celery worker, and Nginx frontend:

   ```bash
   docker compose up --build -d
   ```

3. Access the platform:
   - **Frontend UI**: `http://localhost:3000` (or `http://localhost:${FRONTEND_PORT}`)
   - **Backend API**: `http://localhost:8000`
   - **Swagger Docs** (when `APP_ENV=development`): `http://localhost:8000/docs`
   - **Health Checks**: `http://localhost:8000/api/v1/health/live`, `/api/v1/health/ready`, `/api/v1/health/ai`

### Option B: Local Development (Without Containers for App Processes)

#### 1. Database Setup (PostgreSQL + pgvector + Alembic)

Ensure a PostgreSQL 16 instance with the `vector` (`pgvector`) extension and Redis 7 are running (for example, `docker compose up -d postgres redis`), then apply migrations:

```bash
cd backend
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

alembic upgrade head
```

#### 2. Backend API & Celery Worker

```bash
# Terminal 1: Start FastAPI server
uvicorn app.main:app --app-dir backend --reload --port 8000

# Terminal 2: Start Celery ingestion worker
celery -A app.workers.celery_app.celery_app worker --loglevel=INFO -Q pdiv.ingestion,pdiv.default
```

#### 3. Frontend (React + Vite)

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173/`.

See [docs/deployment.md](docs/deployment.md) for production hardening, backups, and operational guidance.

---

## API Endpoints Overview

Base path: `/api/v1` (Interactive OpenAPI docs at `/docs` in `development` mode).

| Group | Key Endpoints |
| --- | --- |
| **Health** | `GET /health/live`, `GET /health/ready`, `GET /health/ai` |
| **Auth** | `POST /auth/register`, `POST /auth/login`, `POST /auth/refresh`, `POST /auth/logout`, `POST /auth/logout-all`, `GET /auth/me` |
| **Users & Security** | `PATCH /users/me`, `POST /users/me/change-password`, `GET /users/me/sessions`, `DELETE /users/me/sessions/{id}`, `GET /users/me/audit-logs` |
| **Documents** | `POST /documents/upload`, `GET /documents`, `GET /documents/{id}`, `PATCH /documents/{id}`, `DELETE /documents/{id}`, `GET /documents/{id}/download`, `GET /documents/{id}/chunks`, `GET /documents/{id}/status`, `POST /documents/{id}/reprocess`, `POST /documents/{id}/summarize` |
| **Jobs** | `GET /jobs`, `GET /jobs/{job_id}` |
| **Search & RAG** | `POST /search`, `POST /rag/query` |
| **AI Chat** | `POST /conversations`, `GET /conversations`, `GET /conversations/{id}`, `PATCH /conversations/{id}`, `DELETE /conversations/{id}`, `POST /conversations/{id}/messages`, `POST /chat/ask` |
| **Collections & Categories** | `CRUD /collections`, `POST /collections/{id}/documents`, `DELETE /collections/{id}/documents/{doc_id}`, `CRUD /categories` |
| **Analytics** | `GET /analytics/overview`, `GET /analytics/activity`, `GET /analytics/top-documents` |

---

## Screenshots

> Screenshots are not yet bundled in the repository. Run the application locally or via Docker Compose to inspect all 12 SaaS pages (Dashboard, My Documents, Document Details, Smart Search, AI Assistant, Chat History, Collections, Analytics, Profile, and Settings).

---

## Testing & Verification

| Suite | Command | Scope |
| --- | --- | --- |
| Backend Lint | `ruff check backend` | Formatting, imports, bugbear, modernize rules |
| Backend Tests + RAG Eval | `RUN_DB_TESTS=1 pytest backend/tests -v` | Auth, uploads, Celery worker, `pgvector` retrieval, hybrid RAG Recall@K/MRR benchmark, analytics, isolation |
| Frontend Build & Unit | `cd frontend && npm run typecheck && npm run build && npm test` | TypeScript strict check, Vite chunked production build, Vitest component suite |
| Playwright Browser E2E | `cd frontend && npm run test:e2e` (with backend + DB running) | End-to-end Chromium flow across register, upload, ingestion, summary, hybrid search, RAG citations, collections, analytics, settings, and audit logs |
| Compose Validation | `docker compose config --quiet` | Validates full container orchestration definition |

---

## Future Improvements

- Streaming token responses (Server-Sent Events) for real-time AI Assistant replies.
- OCR pipeline integration (e.g., Tesseract / Vision LLM fallback) for scanned image-only PDFs.
- Cross-encoder reranker model option alongside RRF + MMR diversity scoring.
- Exportable research digests and encrypted S3/GCS object storage backend support.

---

## Documentation Index

- [Project Architecture](docs/architecture.md) — Modular monolith design, boundaries, and request/ingestion flows.
- [Database Design](docs/database-design.md) — Normalized schema, pgvector + FTS indexes, and tenant isolation rules.
- [RAG Pipeline](docs/rag-pipeline.md) — Ingestion, hybrid RRF + reranking, grounding, and prompt-injection defenses.
- [API Plan](docs/api-plan.md) — `/api/v1` endpoints, auth flows, schemas, and error envelopes.
- [Directory Structure](docs/directory-structure.md) — Backend, frontend, infra, and test module map.
- [Deployment & Operations Guide](docs/deployment.md) — Containerized setup, production guardrails, backups, and CI/CD.
- [Implementation Roadmap](docs/roadmap.md) & [Dependencies & Env](docs/dependencies-and-env.md)
