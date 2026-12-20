# API Planning Documentation — Personal Data Intelligence Vault

**Base URL:** `/api/v1`  
**Content-Type:** `application/json` (except multipart file upload and binary download)  
**Authentication:** `Authorization: Bearer <access_token>` on all protected routes.

---

## 1. Standard Error Envelope & Status Codes

All error responses follow a consistent JSON envelope:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "Human-readable explanation of the error.",
    "request_id": "2c8d3f2a-...",
    "details": []
  }
}
```

| Status | Meaning |
| --- | --- |
| `200 OK` | Synchronous read/update succeeded |
| `201 Created` | Resource created |
| `202 Accepted` | Async job accepted (upload, reprocess, summarize) |
| `204 No Content` | Deletion succeeded |
| `400 Bad Request` | Malformed request or unsupported operation |
| `401 Unauthorized` | Missing, expired, or invalid token / credentials |
| `403 Forbidden` | Authenticated user lacks permission |
| `404 Not Found` | Resource missing or owned by another user |
| `409 Conflict` | Duplicate email or duplicate collection name |
| `413 Payload Too Large` | File exceeds `MAX_UPLOAD_SIZE_MB` |
| `422 Unprocessable Entity` | Pydantic schema or file validation failure |
| `429 Too Many Requests` | Rate limit exceeded |
| `502 / 503` | Upstream OpenAI API or worker dependency unavailable |

---

## 2. Endpoint Groups

### 2.1 Health (`/api/v1/health`)
- `GET /health/live` — Process liveness check (`200 OK`).
- `GET /health/ready` — Verifies PostgreSQL (`SELECT 1`, `vector` extension) and Redis `PING`.

### 2.2 Authentication (`/api/v1/auth`)
- `POST /auth/register` — Create user account (`email`, `password`, `full_name`), returns user + token pair.
- `POST /auth/login` — Authenticate with email/password (Argon2 verify), creates `refresh_tokens` family, logs `auth.login` / `auth.login_failed`.
- `POST /auth/refresh` — Rotate refresh token (rejects & revokes family on reuse).
- `POST /auth/logout` — Revokes current refresh token family (`audit_logs`: `auth.logout`).
- `POST /auth/logout-all` — Revokes all active refresh tokens for current user.
- `GET /auth/me` — Returns current user profile.

### 2.3 Users, Profile, Settings & Audit Logs (`/api/v1/users`)
- `PATCH /users/me` — Update `full_name` and user `preferences` JSONB.
- `POST /users/me/change-password` — Verify current password (Argon2), update hash, revoke old refresh tokens.
- `GET /users/me/sessions` — List active refresh token sessions (`user_agent`, `ip_address`, `created_at`).
- `DELETE /users/me/sessions/{session_id}` — Revoke a specific session.
- `GET /users/me/audit-logs` — Paginated personal security & activity log (`action`, `resource_type`, `status`, `created_at`).

### 2.4 Documents & Processing Status (`/api/v1/documents`)
- `POST /documents/upload` — Multipart upload (`file`, optional `title`, optional `collection_id`). Validates extension/MIME/size, saves file, creates DB + job rows, enqueues Celery task -> `202 Accepted`.
- `GET /documents` — Paginated list with filters: `q`, `status`, `category`, `file_extension`, `collection_id`, `sort_by`, `sort_order`.
- `GET /documents/{document_id}` — Full document metadata, summary, category, tags, extracted preview, chunk count, and latest job status.
- `PATCH /documents/{document_id}` — Rename `title`, update `category` or `tags`.
- `DELETE /documents/{document_id}` — Delete document, cascade chunks/jobs/collection links, remove file on disk (`204 No Content`).
- `GET /documents/{document_id}/download` — Streams original file with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`.
- `GET /documents/{document_id}/chunks` — Paginated extracted chunks (`chunk_index`, `page_number`, `section_title`, `content`, `token_count`) for Document Details inspection.
- `GET /documents/{document_id}/status` — Lightweight status endpoint for UI polling (`processing_status`, `progress_pct`, `current_stage`, `processing_error`).
- `POST /documents/{document_id}/reprocess` — Re-queues extraction/chunking/embedding after failure or config change (`202 Accepted`).
- `POST /documents/{document_id}/summarize` — Generates or refreshes AI summary + auto-categorization (`202 Accepted` or synchronous option).

### 2.5 Background Jobs (`/api/v1/jobs`)
- `GET /jobs` — Paginated list of user's processing jobs (`status`, `job_type`, `document_id`, `progress_pct`, `error_message`).
- `GET /jobs/{job_id}` — Detailed job status and error diagnostics.

### 2.6 Semantic & Hybrid Search (`/api/v1/search`)
- `POST /search` — Body: `{ "query": "...", "mode": "hybrid" | "semantic" | "keyword", "top_k": 10, "document_ids": [...], "collection_id": "...", "category": "..." }`.
  - Returns ranked chunk matches with `document_id`, `document_title`, `page_number`, `page_end`, `snippet`, `vector_score`, `keyword_score`, `combined_score`, and `highlights`.

### 2.7 AI Assistant & Conversations (`/api/v1/conversations`)
- `POST /conversations` — Create conversation (`title` optional, `scope_type`: `all | document | collection`, `document_id`, `collection_id`).
- `GET /conversations` — List user's conversations ordered by `updated_at DESC`, filterable by `scope_type`, `q`.
- `GET /conversations/{conversation_id}` — Fetch conversation metadata + full ordered `messages` + `sources`.
- `PATCH /conversations/{conversation_id}` — Rename conversation title.
- `DELETE /conversations/{conversation_id}` — Delete conversation and messages (`204 No Content`).
- `POST /conversations/{conversation_id}/messages` — Submit user question; runs RAG pipeline, persists user + assistant messages + `message_sources`, and returns assistant message with citations & page numbers.
- `POST /chat/ask` — Convenience endpoint to auto-create a conversation (if `conversation_id` omitted) and answer in one call.

### 2.8 Collections (`/api/v1/collections`)
- `POST /collections` — Create collection (`name`, `description`, `color`).
- `GET /collections` — List user collections with `document_count` and `total_size_bytes`.
- `GET /collections/{collection_id}` — Collection details + member documents.
- `PATCH /collections/{collection_id}` — Update `name`, `description`, `color`.
- `DELETE /collections/{collection_id}` — Delete collection (does not delete underlying documents).
- `POST /collections/{collection_id}/documents` — Add document(s) `{ "document_ids": [...] }` (verifies user owns both).
- `DELETE /collections/{collection_id}/documents/{document_id}` — Remove document from collection.

### 2.9 Analytics (`/api/v1/analytics`)
- `GET /analytics/overview` — Real aggregated stats from PostgreSQL:
  - Total documents, total storage bytes, total chunks, total collections, total conversations, total AI queries.
  - Breakdown by `processing_status`, `file_extension`, and `category`.
- `GET /analytics/activity` — Time-series counts (`days=7|30|90`) for uploads, AI queries, and failed jobs.
- `GET /analytics/top-documents` — Most-cited documents across `message_sources`.
