# Backend & Frontend Directory Structure

## 1. Repository Layout

```text
PERSONAL DATA INTELLIGENCE VAULT/
├── .env.example
├── .gitignore
├── README.md
├── docker-compose.yml                  # (Phase 16) Full multi-container orchestration
├── docs/
│   ├── architecture.md                 # Modular monolith design & flows
│   ├── database-design.md              # 11-table PostgreSQL + pgvector schema
│   ├── rag-pipeline.md                 # 10-step ingestion & 11-step QA pipeline
│   ├── directory-structure.md          # This file
│   ├── api-plan.md                     # Versioned REST API contract
│   ├── roadmap.md                      # 16-phase build & verification plan
│   └── dependencies-and-env.md         # Packages, env vars, local tooling
├── infra/
│   └── docker/                         # (Phase 16) Dockerfiles & Nginx/Postgres init scripts
├── .github/
│   └── workflows/                      # (Phase 16) GitHub Actions CI/CD pipelines
├── backend/
│   ├── pyproject.toml                  # (Phase 2) Python dependencies & Ruff/Pytest config
│   ├── alembic.ini                     # (Phase 2) Alembic migration config
│   ├── alembic/
│   │   ├── env.py                      # (Phase 2) Migration runner environment
│   │   └── versions/                   # Database schema revisions
│   ├── storage/
│   │   └── uploads/                    # Local user-isolated file storage (gitignored)
│   ├── app/
│   │   ├── main.py                     # (Phase 2) FastAPI app factory, middleware, exception handlers
│   │   ├── api/
│   │   │   ├── deps.py                 # (Phase 2/3) Shared DI dependencies (DB, current_user)
│   │   │   └── v1/
│   │   │       ├── router.py           # (Phase 2) Aggregates v1 route modules
│   │   │       └── routes/
│   │   │           ├── health.py       # (Phase 2) Liveness & readiness (DB/Redis)
│   │   │           ├── auth.py         # (Phase 3) Register, login, refresh, logout, me
│   │   │           ├── documents.py    # (Phase 4/5/11) Upload, list, view, download, rename, delete, summary
│   │   │           ├── jobs.py         # (Phase 6) Processing job status & retry
│   │   │           ├── search.py       # (Phase 8) Semantic & hybrid search
│   │   │           ├── chat.py         # (Phase 10) Conversations, RAG QA, history
│   │   │           ├── collections.py  # (Phase 12) Collection CRUD & membership
│   │   │           ├── analytics.py    # (Phase 12) Vault metrics, usage, activity
│   │   │           └── users.py        # (Phase 3/12) Profile, preferences, security audit log
│   │   ├── core/
│   │   │   ├── config.py               # (Phase 2) Pydantic BaseSettings configuration
│   │   │   ├── exceptions.py           # (Phase 2) Typed domain & HTTP exceptions
│   │   │   └── logging.py              # (Phase 2) Structured JSON logger & request IDs
│   │   ├── db/
│   │   │   ├── base.py                 # (Phase 2) SQLAlchemy DeclarativeBase & mixins
│   │   │   └── session.py              # (Phase 2) Async (FastAPI) & Sync (Celery) engines
│   │   ├── models/                     # (Phase 2) SQLAlchemy 2.0 ORM models (11 tables)
│   │   ├── schemas/                    # (Phase 2+) Pydantic v2 request/response DTOs
│   │   ├── repositories/               # (Phase 3+) User-scoped SQLAlchemy data access
│   │   ├── services/                   # (Phase 3+) Business logic & transaction orchestration
│   │   ├── security/                   # (Phase 3/4) Argon2, JWT, file validation, path guards
│   │   ├── ai/                         # (Phase 7/9/11) BGE embedder, OpenAI client, prompts
│   │   ├── rag/                        # (Phase 5/8/9) Extractors, chunker, hybrid retriever, reranker, QA
│   │   └── workers/
│   │       ├── celery_app.py           # (Phase 6) Celery application & task routing
│   │       └── tasks/
│   │           └── document_tasks.py   # (Phase 6) Ingestion, reprocessing, summarization tasks
│   └── tests/
│       ├── conftest.py                 # (Phase 2+) Test DB fixtures & factories
│       ├── unit/                       # Pure logic tests (chunking, RRF, validators, security)
│       └── integration/                # FastAPI TestClient + DB + worker integration tests
└── frontend/
    ├── package.json                    # (Phase 13) React, TS, Tailwind, Axios, Router, Vitest, Playwright
    ├── tsconfig.json                   # (Phase 13) Strict TypeScript configuration
    ├── vite.config.ts                  # (Phase 13) Vite + Vitest configuration
    ├── playwright.config.ts            # (Phase 15) E2E test configuration
    ├── e2e/                            # (Phase 15) Playwright end-to-end specs
    └── src/
        ├── main.tsx                    # App bootstrap
        ├── App.tsx                     # Root providers & router
        ├── api/                        # Axios instance (JWT refresh interceptor) & typed endpoint modules
        ├── components/
        │   ├── layout/                 # AppShell, Sidebar, TopBar, ProtectedRoute
        │   ├── ui/                     # Reusable buttons, cards, modals, badges, toasts, skeletons
        │   ├── documents/              # UploadDropzone, DocumentTable, StatusBadge, SummaryCard
        │   ├── chat/                   # ChatWindow, MessageBubble, CitationDrawer, ScopeSelector
        │   └── analytics/              # Charts & KPI cards (using real API data)
        ├── context/                    # AuthContext, ToastContext
        ├── hooks/                      # Custom hooks (polling, debounce, auth)
        ├── pages/                      # 12 core SaaS pages (Login, Register, Dashboard, etc.)
        ├── routes/                     # Route definitions
        ├── types/                      # Shared TypeScript interfaces matching backend schemas
        ├── utils/                      # Formatters (bytes, dates, status colors)
        └── test/                       # Vitest unit/component tests
```

---

## 2. Frontend Page-to-Route Mapping

| Page | Route | Primary Purpose |
| --- | --- | --- |
| Login | `/login` | Email/password sign-in, error feedback, redirect to dashboard |
| Registration | `/register` | Account creation with password strength rules |
| Dashboard | `/` | Live KPIs, recent documents, processing queue, quick upload & chat |
| My Documents | `/documents` | Search/filter library, upload dropzone, bulk/row actions, status badges |
| Document Details | `/documents/:id` | Metadata, AI summary & category, text preview, chunk stats, doc-scoped chat CTA, download/rename/delete/reprocess |
| Smart Search | `/search` | Mode switch (Semantic vs Hybrid), collection/category filter, highlighted snippets & page numbers |
| AI Assistant | `/assistant` | Multi-doc / single-doc / collection RAG chat with expandable citation cards & page references |
| Chat History | `/history` | Browse, resume, rename, or delete saved conversations |
| Collections | `/collections` | Create/edit/delete collections, assign/remove documents, open collection-scoped chat |
| Analytics | `/analytics` | Document breakdown, chunk/storage metrics, query volume, processing success/failure charts |
| Profile | `/profile` | Edit display name, inspect account & active sessions, view personal audit log |
| Settings | `/settings` | Password change, default search mode, top-k / citation preferences, session revocation |
