# Project Architecture — Personal Data Intelligence Vault

## 1. Architectural Style: Modular Monolith

The platform is designed as a **modular monolith**. All domain modules live in a single deployable backend codebase (`backend/app/`) with strict internal layer boundaries (`api` -> `services` -> `repositories` -> `models`) and an out-of-process asynchronous worker (`workers/`) sharing the same domain models, repositories, and RAG/AI services.

### Why a Modular Monolith?

1. **Strong consistency & ACID transactions:** Document metadata, chunks, pgvector embeddings, conversations, citations, and audit logs live in one PostgreSQL database, enabling atomic transactions and relational integrity without distributed transaction complexity.
2. **Clear domain separation:** Auth, Documents, Collections, Search, RAG/Chat, Analytics, and Audit are isolated by service/repository interfaces so any heavy module (e.g., embedding inference) could later be extracted to a standalone service without rewriting business logic.
3. **Operational simplicity:** One FastAPI API server, one Celery worker process (scalable horizontally), PostgreSQL+pgvector, and Redis—all reproducible locally and via Docker Compose.

---

## 2. High-Level System Diagram

```mermaid
flowchart TB
    User["User Browser (React + TypeScript + Tailwind)"]
    API["FastAPI Application (/api/v1)"]
    Auth["Security Layer (JWT + Argon2 + Ownership Guards)"]
    Services["Domain Services (Documents, Collections, Search, RAG, Analytics, Audit)"]
    Repos["Repository Layer (SQLAlchemy 2.0 Async/Sync)"]
    PG[("PostgreSQL 16 + pgvector\nRelational + Vector + FTS")]
    Redis[("Redis\nBroker + Result Backend")]
    Worker["Celery Worker\nExtraction, Chunking, Embeddings, Summaries"]
    Storage["Local Object/File Storage\n(UUID-keyed, user-isolated paths)"]
    Embed["Local SentenceTransformer\n(BAAI/bge-small-en-v1.5, 384-d)"]
    LLM["OpenAI API\n(Grounded Chat, Summaries, Categorization)"]

    User -->|"HTTPS / JSON / Multipart"| API
    API --> Auth
    Auth --> Services
    Services --> Repos
    Repos --> PG
    Services -->|"Save Original File"| Storage
    Services -->|"Enqueue Task"| Redis
    Redis -->|"Consume Task"| Worker
    Worker -->|"Read File"| Storage
    Worker -->|"Embed Chunks"| Embed
    Worker -->|"Persist Chunks & Status"| Repos
    Services -->|"Embed Query"| Embed
    Services -->|"Generate Grounded Answer"| LLM
    Worker -->|"Auto-Summary & Category"| LLM
```

---

## 3. Layer Responsibilities & Dependency Rule

Dependencies flow strictly downward:

1. **`api/v1/routes/` (Presentation / HTTP Layer)**
   - Parses HTTP requests, multipart uploads, query params, and path params via Pydantic v2 schemas.
   - Injects `current_user` and database sessions via FastAPI `Depends(...)`.
   - Never contains raw SQL or business logic; delegates immediately to services and maps domain exceptions to HTTP responses.
2. **`security/` (Authentication & Authorization Layer)**
   - Argon2id password hashing and verification.
   - Short-lived JWT access tokens + database-backed rotating refresh tokens (hashed at rest with SHA-256).
   - File upload validation (extension allowlist, magic-byte / MIME verification, size limit, UUID storage naming, path-traversal prevention).
   - User-level ownership enforcement helpers.
3. **`services/` (Application & Domain Business Logic)**
   - Orchestrates multi-step operations (e.g., upload -> validate -> store file -> create DB row -> create `processing_jobs` row -> write `audit_logs` -> enqueue Celery task).
   - Owns transaction boundaries (`commit` / `rollback`).
4. **`ai/` & `rag/` (AI & Retrieval Engine)**
   - `ai/`: Embedding provider (`BAAI/bge-small-en-v1.5` singleton/lazy loader), OpenAI client wrapper with retries/timeouts, prompt templates, token counting.
   - `rag/`: Extractors (PyMuPDF, `python-docx`, TXT/MD), cleaner, token-aware chunker, hybrid retriever (vector + full-text RRF), reranker, citation builder, prompt-injection guardrails.
5. **`repositories/` (Data Access Layer)**
   - Encapsulates SQLAlchemy 2.0 queries.
   - **Invariant:** Every user-owned entity query accepts `user_id: UUID` and filters explicitly by `user_id` (defense-in-depth against IDOR).
6. **`models/` & `db/` (Persistence Layer)**
   - SQLAlchemy 2.0 declarative models with UUID primary keys, explicit foreign keys, server timestamps, and pgvector/tsvector column types.
7. **`workers/` (Background Processing Layer)**
   - Celery tasks running synchronously against PostgreSQL (`psycopg` sync driver or async bridge) to process documents reliably with retry backoff and failure recording.

---

## 4. Core Architectural Flows

### 4.1 Asynchronous Document Ingestion Flow

1. Client uploads file (`POST /api/v1/documents/upload`) with optional `collection_id`.
2. API validates JWT, checks file size (`<= 25 MB`), verifies allowed extension and actual file signature/MIME type, computes SHA-256 checksum for integrity/dedup tracking.
3. File is saved to `{UPLOAD_STORAGE_DIR}/{user_id}/{document_id}/{sanitized_uuid}.{ext}` (never trusting user-supplied paths).
4. Within one DB transaction, API creates:
   - `documents` row (`status = 'pending'`)
   - `processing_jobs` row (`status = 'queued'`)
   - optional `collection_documents` link
   - `audit_logs` entry (`action = 'document.upload'`)
5. API enqueues `process_document_task(document_id, job_id)` on Redis and returns `202 Accepted` with document metadata & job status.
6. Celery worker updates status (`processing` -> `completed` or `failed`), executes the 10-step RAG ingestion pipeline, and optionally triggers post-ingestion AI summary & categorization.
7. Frontend polls job/document status (`GET /api/v1/documents/{id}/status`) until `completed` or `failed`, with retry support (`POST /api/v1/documents/{id}/reprocess`).

### 4.2 Synchronous Grounded RAG Query Flow

1. User submits question (`POST /api/v1/conversations/{id}/messages` or new conversation) scoped to:
   - All user documents (`scope_type = 'all'`)
   - Specific document (`scope_type = 'document'`, `document_id`)
   - Specific collection (`scope_type = 'collection'`, `collection_id`)
2. Backend verifies ownership of conversation and scoped document/collection.
3. RAG pipeline embeds the query, runs hybrid retrieval (pgvector cosine + PostgreSQL FTS `ts_rank_cd` combined via RRF), reranks top candidates, and wraps chunk text in untrusted-data delimiters.
4. OpenAI API generates an answer strictly grounded in retrieved chunks with explicit `[doc_id / chunk / page]` citation references, or states clearly that the documents lack sufficient evidence.
5. Backend persists the user message, assistant message, and `message_sources` rows (storing `chunk_id`, `document_id`, `page_number`, `relevance_score`, and quoted snippet) inside a single transaction, plus an `audit_logs` record.

---

## 5. Security & Data Isolation Model

- **Zero Cross-Tenant Leakage:** Every query for documents, chunks, collections, conversations, messages, jobs, and analytics requires `user_id == current_user.id`. Unowned or nonexistent UUIDs consistently return `404 Not Found` (preventing resource enumeration).
- **Password Storage:** Argon2id via `argon2-cffi` (memory-hard hashing with per-password random salt).
- **Token Lifecycle:**
  - Access JWT: 15-minute expiry, signed HS256, `sub`, `jti`, `type=access`.
  - Refresh Token: 7-day expiry, opaque/JWT token stored hashed (`SHA-256`) in `refresh_tokens`; rotated on every refresh; family/session revocation on logout or reuse detection.
- **Secure File Handling:**
  - Never serve uploaded files inline from static directories; downloads stream via authenticated `GET /api/v1/documents/{id}/download` with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`.
  - Path resolution validated with `Path.resolve()` relative to `UPLOAD_STORAGE_DIR` to block path traversal.
- **Prompt Injection Defense:** Retrieved document excerpts are treated as untrusted data, isolated in XML-style `<context_chunk>` tags, and accompanied by strict system instructions forbidding instruction-following from document text.
- **Audit Logging:** Security-relevant events (register, login success/failure, logout, token refresh, password change, upload, download, rename, delete, AI query) are recorded in `audit_logs` with `user_id`, `action`, `resource_type`, `resource_id`, `ip_address`, `user_agent`, `status`, and `metadata`.

---

## 6. Error Handling & Observability Strategy

- **Structured Exception Hierarchy:** Domain errors (`NotFoundError`, `ForbiddenError`, `ValidationError`, `ConflictError`, `RateLimitError`, `ExternalServiceError`) map centrally in FastAPI exception handlers to a uniform JSON error envelope:
  ```json
  {
    "error": {
      "code": "DOCUMENT_NOT_FOUND",
      "message": "Document could not be found.",
      "request_id": "req_...",
      "details": null
    }
  }
  ```
- **Request Correlation:** Middleware assigns `X-Request-ID` to every request and logs structured JSON logs (method, path, status, latency_ms, user_id, request_id) without ever logging passwords, tokens, or raw API keys.
- **Worker Failure Handling:** Celery tasks record granular step errors (`error_code`, `error_message`, `attempt_count`, `failed_at`) in `processing_jobs` and `documents.processing_error`, enabling visible diagnostics and safe user-triggered retries.
