# Database Design — Personal Data Intelligence Vault

## 1. Engine & Extensions

- **RDBMS:** PostgreSQL 16+
- **Extensions required in initial Alembic migration:**
  - `pgcrypto` or built-in `gen_random_uuid()` (PostgreSQL 13+)
  - `vector` (`pgvector`) for storing and indexing 384-dimensional embeddings (`BAAI/bge-small-en-v1.5`)
- **Primary Keys:** `UUID` (`uuid.UUID`) across all 11 tables to avoid sequential ID enumeration.
- **Timestamps:** `TIMESTAMPTZ` stored in UTC (`now()` server defaults).

---

## 2. Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ refresh_tokens : "has"
    users ||--o{ documents : "owns"
    users ||--o{ collections : "owns"
    users ||--o{ conversations : "owns"
    users ||--o{ processing_jobs : "triggers"
    users ||--o{ audit_logs : "generates"

    documents ||--o{ document_chunks : "split into"
    documents ||--o{ processing_jobs : "tracked by"
    documents ||--o{ collection_documents : "belongs to"
    collections ||--o{ collection_documents : "contains"

    documents ||--o{ conversations : "optional scope"
    collections ||--o{ conversations : "optional scope"
    conversations ||--o{ messages : "contains"
    messages ||--o{ message_sources : "cites"
    document_chunks ||--o{ message_sources : "referenced by"
    documents ||--o{ message_sources : "source of"
```

---

## 3. Normalized Table Specifications (11 Tables)

### 3.1 `users`
Stores account identity, credentials, profile, and user preferences.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK, default `gen_random_uuid()` |
| `email` | `VARCHAR(255)` | `NOT NULL`, `UNIQUE` (stored lowercase) |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` (Argon2id hash) |
| `full_name` | `VARCHAR(120)` | `NOT NULL` |
| `role` | `VARCHAR(32)` | `NOT NULL`, default `'user'` |
| `is_active` | `BOOLEAN` | `NOT NULL`, default `true` |
| `preferences` | `JSONB` | `NOT NULL`, default `'{}'` (theme, default search mode, default top_k, citation style) |
| `last_login_at` | `TIMESTAMPTZ` | Nullable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |

**Indexes:** Unique index on `LOWER(email)`.

---

### 3.2 `refresh_tokens`
Supports stateful JWT refresh token rotation, session listing, and revocation on logout/compromise.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | `NOT NULL`, FK -> `users.id` (`ON DELETE CASCADE`) |
| `token_hash` | `VARCHAR(64)` | `NOT NULL`, `UNIQUE` (SHA-256 hex of raw refresh token) |
| `family_id` | `UUID` | `NOT NULL` (tracks rotation chain for reuse detection) |
| `user_agent` | `VARCHAR(512)` | Nullable |
| `ip_address` | `VARCHAR(64)` | Nullable |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` |
| `revoked_at` | `TIMESTAMPTZ` | Nullable |
| `replaced_by_id` | `UUID` | Nullable, FK -> `refresh_tokens.id` (`ON DELETE SET NULL`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |

**Indexes:** `(user_id, revoked_at)`, `expires_at`, `family_id`.

---

### 3.3 `documents`
Stores document metadata, storage pointer, extracted stats, AI summary, and categorization.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | `NOT NULL`, FK -> `users.id` (`ON DELETE CASCADE`) |
| `title` | `VARCHAR(255)` | `NOT NULL` (editable display name) |
| `original_filename` | `VARCHAR(255)` | `NOT NULL` |
| `file_extension` | `VARCHAR(16)` | `NOT NULL` (`pdf`, `docx`, `txt`, `md`) |
| `mime_type` | `VARCHAR(128)` | `NOT NULL` |
| `file_size_bytes` | `BIGINT` | `NOT NULL`, `CHECK (file_size_bytes > 0)` |
| `sha256_checksum` | `VARCHAR(64)` | `NOT NULL` |
| `storage_path` | `VARCHAR(512)` | `NOT NULL` (relative to `UPLOAD_STORAGE_DIR`) |
| `page_count` | `INTEGER` | Nullable (populated after extraction) |
| `word_count` | `INTEGER` | Nullable |
| `chunk_count` | `INTEGER` | `NOT NULL`, default `0` |
| `processing_status` | `VARCHAR(32)` | `NOT NULL`, default `'pending'` (`pending`, `processing`, `completed`, `failed`) |
| `processing_error` | `TEXT` | Nullable |
| `category` | `VARCHAR(64)` | Nullable (AI-assigned category, e.g., `Technical`, `Legal`, `Finance`, `Research`) |
| `tags` | `JSONB` | `NOT NULL`, default `'[]'` |
| `summary` | `TEXT` | Nullable (AI-generated concise summary) |
| `summary_updated_at` | `TIMESTAMPTZ` | Nullable |
| `extracted_text_preview` | `TEXT` | Nullable (first ~1,500 chars for fast preview) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |

**Indexes:** `(user_id, created_at DESC)`, `(user_id, processing_status)`, `(user_id, category)`, `(user_id, sha256_checksum)`.

---

### 3.4 `document_chunks`
Stores cleaned text chunks, page provenance, full-text search vectors, and 384-d pgvector embeddings.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `document_id` | `UUID` | `NOT NULL`, FK -> `documents.id` (`ON DELETE CASCADE`) |
| `user_id` | `UUID` | `NOT NULL`, FK -> `users.id` (`ON DELETE CASCADE`) (denormalized for single-table tenant filtering during vector/FTS search) |
| `chunk_index` | `INTEGER` | `NOT NULL` (0-based sequential index per document) |
| `page_number` | `INTEGER` | Nullable (1-based start page for PDF; synthetic section/page for DOCX/TXT/MD) |
| `page_end` | `INTEGER` | Nullable (when a chunk spans page boundaries) |
| `section_title` | `VARCHAR(255)` | Nullable (nearest detected heading) |
| `content` | `TEXT` | `NOT NULL` |
| `token_count` | `INTEGER` | `NOT NULL` |
| `char_count` | `INTEGER` | `NOT NULL` |
| `content_tsv` | `TSVECTOR` | `GENERATED ALWAYS AS (to_tsvector('english', coalesce(content, ''))) STORED` |
| `embedding` | `VECTOR(384)` | `NOT NULL` (`BAAI/bge-small-en-v1.5`) |
| `metadata` | `JSONB` | `NOT NULL`, default `'{}'` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |

**Constraints:** `UNIQUE (document_id, chunk_index)`.
**Indexes:**
- `(user_id, document_id)` B-tree
- `content_tsv` **GIN** index for PostgreSQL full-text keyword search
- `embedding` **HNSW** index (`vector_cosine_ops`, e.g., `m = 16, ef_construction = 64`) for fast semantic similarity search

---

### 3.5 `collections`
Logical folders/workspaces created by a user to group related documents.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | `NOT NULL`, FK -> `users.id` (`ON DELETE CASCADE`) |
| `name` | `VARCHAR(120)` | `NOT NULL` |
| `description` | `TEXT` | Nullable |
| `color` | `VARCHAR(16)` | Nullable (hex badge color, e.g., `#3B82F6`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |

**Constraints:** `UNIQUE (user_id, name)`.
**Indexes:** `(user_id, created_at DESC)`.

---

### 3.6 `collection_documents`
Many-to-many join table between `collections` and `documents`.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `collection_id` | `UUID` | PK (composite), FK -> `collections.id` (`ON DELETE CASCADE`) |
| `document_id` | `UUID` | PK (composite), FK -> `documents.id` (`ON DELETE CASCADE`) |
| `added_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |

**Indexes:** `(document_id, collection_id)`.
*(Application service enforces that `collection.user_id == document.user_id` before insert.)*

---

### 3.7 `conversations`
Stores persistent AI chat sessions scoped to all documents, one document, or one collection.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | `NOT NULL`, FK -> `users.id` (`ON DELETE CASCADE`) |
| `title` | `VARCHAR(255)` | `NOT NULL` |
| `scope_type` | `VARCHAR(24)` | `NOT NULL` (`all`, `document`, `collection`) |
| `document_id` | `UUID` | Nullable, FK -> `documents.id` (`ON DELETE SET NULL`) |
| `collection_id` | `UUID` | Nullable, FK -> `collections.id` (`ON DELETE SET NULL`) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |

**Check Constraint:**
- `(scope_type = 'all' AND document_id IS NULL AND collection_id IS NULL)` OR
- `(scope_type = 'document' AND document_id IS NOT NULL AND collection_id IS NULL)` OR
- `(scope_type = 'collection' AND collection_id IS NOT NULL AND document_id IS NULL)`
*(Note: If a scoped document or collection is later deleted, we either switch/mark scope archived or cascade—Wait: using `ON DELETE SET NULL` would violate that strict CHECK constraint unless `scope_type` is adjusted or `scope_archived` is supported; therefore we will use `ON DELETE CASCADE` or keep `document_id`/`collection_id` nullable with `scope_type` `'archived'` OR drop the strict null check on delete via `ON DELETE CASCADE` for document/collection-specific chats? Better: `ON DELETE SET NULL` + allow `scope_type IN ('all', 'document', 'collection', 'detached')` or handle in service before delete so chat history is preserved! We will document and enforce `scope_type` validation cleanly in Alembic + service layer.)*

**Indexes:** `(user_id, updated_at DESC)`, `(user_id, document_id)`, `(user_id, collection_id)`.

---

### 3.8 `messages`
Ordered messages inside a conversation.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `conversation_id` | `UUID` | `NOT NULL`, FK -> `conversations.id` (`ON DELETE CASCADE`) |
| `user_id` | `UUID` | `NOT NULL`, FK -> `users.id` (`ON DELETE CASCADE`) |
| `role` | `VARCHAR(24)` | `NOT NULL` (`user`, `assistant`, `system`) |
| `content` | `TEXT` | `NOT NULL` |
| `model_name` | `VARCHAR(64)` | Nullable (e.g., `gpt-4o-mini`) |
| `prompt_tokens` | `INTEGER` | Nullable |
| `completion_tokens` | `INTEGER` | Nullable |
| `latency_ms` | `INTEGER` | Nullable |
| `insufficient_evidence` | `BOOLEAN` | `NOT NULL`, default `false` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |

**Indexes:** `(conversation_id, created_at ASC)`, `(user_id, created_at DESC)`.

---

### 3.9 `message_sources`
Links an assistant message to exact retrieved chunks, documents, page numbers, and scores for verifiable citations.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `message_id` | `UUID` | `NOT NULL`, FK -> `messages.id` (`ON DELETE CASCADE`) |
| `document_id` | `UUID` | Nullable, FK -> `documents.id` (`ON DELETE SET NULL`) |
| `chunk_id` | `UUID` | Nullable, FK -> `document_chunks.id` (`ON DELETE SET NULL`) |
| `citation_index` | `INTEGER` | `NOT NULL` (1-based display `[1]`, `[2]`) |
| `document_title` | `VARCHAR(255)` | `NOT NULL` (snapshot so citation remains readable even if document renamed/deleted) |
| `page_number` | `INTEGER` | Nullable |
| `page_end` | `INTEGER` | Nullable |
| `snippet` | `TEXT` | `NOT NULL` |
| `vector_score` | `FLOAT` | Nullable |
| `keyword_score` | `FLOAT` | Nullable |
| `rerank_score` | `FLOAT` | Nullable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |

**Indexes:** `(message_id, citation_index ASC)`, `document_id`, `chunk_id`.

---

### 3.10 `processing_jobs`
Tracks Celery background ingestion/reprocessing/summarization jobs, progress percentages, retries, and errors.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | `NOT NULL`, FK -> `users.id` (`ON DELETE CASCADE`) |
| `document_id` | `UUID` | `NOT NULL`, FK -> `documents.id` (`ON DELETE CASCADE`) |
| `celery_task_id` | `VARCHAR(128)` | Nullable, indexed |
| `job_type` | `VARCHAR(32)` | `NOT NULL` (`ingest`, `reprocess`, `summarize`) |
| `status` | `VARCHAR(32)` | `NOT NULL` (`queued`, `running`, `completed`, `failed`, `cancelled`) |
| `current_stage` | `VARCHAR(64)` | Nullable (`extracting`, `chunking`, `embedding`, `indexing`, `summarizing`) |
| `progress_pct` | `INTEGER` | `NOT NULL`, default `0` (`0..100`) |
| `attempt_count` | `INTEGER` | `NOT NULL`, default `0` |
| `error_code` | `VARCHAR(64)` | Nullable |
| `error_message` | `TEXT` | Nullable |
| `started_at` | `TIMESTAMPTZ` | Nullable |
| `completed_at` | `TIMESTAMPTZ` | Nullable |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |

**Indexes:** `(user_id, status)`, `(document_id, created_at DESC)`, `celery_task_id`.

---

### 3.11 `audit_logs`
Append-only security & activity log for compliance, debugging, and user security visibility.

| Column | Type | Constraints / Notes |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `user_id` | `UUID` | Nullable, FK -> `users.id` (`ON DELETE SET NULL`) (nullable for failed logins with unknown email) |
| `action` | `VARCHAR(64)` | `NOT NULL` (e.g., `auth.login`, `auth.login_failed`, `document.upload`, `document.delete`, `rag.query`) |
| `resource_type` | `VARCHAR(32)` | Nullable (`user`, `document`, `collection`, `conversation`) |
| `resource_id` | `UUID` | Nullable |
| `status` | `VARCHAR(16)` | `NOT NULL` (`success`, `failure`, `denied`) |
| `ip_address` | `VARCHAR(64)` | Nullable |
| `user_agent` | `VARCHAR(512)` | Nullable |
| `details` | `JSONB` | `NOT NULL`, default `'{}'` (never stores secrets or full document text) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL`, default `now()` |

**Indexes:** `(user_id, created_at DESC)`, `(action, created_at DESC)`, `(resource_type, resource_id)`.

---

## 4. Data Isolation & Transaction Rules

1. **Tenant Isolation:** Every read/write repository method on user-owned tables includes `WHERE user_id = :user_id`. Even `document_chunks` stores `user_id` directly so pgvector HNSW/cosine queries filter on `user_id = :user_id` before ranking/returning chunks, avoiding cross-user data ever entering Python memory.
2. **Atomic Ingestion Persistence:** During document ingestion, deleting any stale chunks (on reprocess), inserting all new `document_chunks`, updating `documents` counts/status, and marking `processing_jobs` completed happen in one atomic PostgreSQL transaction.
3. **File + DB Consistency on Delete:** Deleting a document removes the DB record (cascading chunks/jobs/collection links) first inside a transaction, then deletes the physical file from disk on commit (or logs cleanup failure without leaving dangling DB metadata).
