# Deployment & Operations Guide

This guide covers running **Personal Data Intelligence Vault** locally for development, deploying the full containerized stack with Docker Compose, and hardening production deployments.

---

## 1. Prerequisites

- **Docker Engine & Docker Compose v2** (recommended full-stack deployment)
- Or for bare-metal local development:
  - Python `3.12+`
  - Node.js `20+` / `22+`
  - PostgreSQL `16` with `pgvector` extension enabled
  - Redis `7+`
- Optional for live LLM synthesis & summarization: a valid `OPENAI_API_KEY` (embedding & vector/hybrid retrieval work fully offline using `BAAI/bge-small-en-v1.5`).

---

## 2. Containerized Deployment (Docker Compose)

1. **Configure Environment Variables**:

   ```bash
   cp .env.example .env
   ```

   Edit `.env` before deploying outside local development:
   - Set `APP_ENV=production` and `DEBUG=false`.
   - Generate a strong random `SECRET_KEY` (minimum 32 characters; e.g. `openssl rand -hex 32`).
   - Replace `POSTGRES_PASSWORD`.
   - Set `CORS_ORIGINS` to your deployed origin(s), e.g. `["https://vault.example.com"]` (wildcards `*` are blocked when `APP_ENV=production`).
   - Set `OPENAI_API_KEY` (optional if only running search/storage, required for live GPT answer generation and summaries).

2. **Build & Start All Services**:

   ```bash
   docker compose up --build -d
   ```

   Service startup order enforced by health checks:
   1. `postgres` (`pgvector/pgvector:pg16`) and `redis` (`redis:7-alpine`) start and pass health probes.
   2. `migrate` runs `alembic upgrade head` once and exits cleanly (`0`).
   3. `backend` (FastAPI + Uvicorn, 2 workers) and `worker` (Celery consuming `pdiv.ingestion,pdiv.default`) start and share persistent volumes (`pdiv_uploads`, `pdiv_model_cache`).
   4. `frontend` (Nginx serving the production React bundle and reverse-proxying `/api/` -> `backend:8000`) becomes available at `http://localhost:3000`.

3. **Verify Health Probes**:

   - Frontend static & proxy health: `GET http://localhost:3000/healthz` -> `ok`
   - Backend process liveness: `GET http://localhost:8000/api/v1/health/live` -> `{"status":"ok",...}`
   - Full dependency readiness (PostgreSQL + `pgvector` + Redis): `GET http://localhost:8000/api/v1/health/ready` -> `{"status":"ready",...}` (returns HTTP `503` if PostgreSQL, `pgvector`, or Redis is unreachable).

4. **Stop & Clean Up**:

   ```bash
   docker compose down          # stops containers cleanly, preserves volumes
   docker compose down -v       # removes containers AND persistent database/upload volumes
   ```

---

## 3. Production Security Checklist

The application enforces several fail-closed guardrails in `backend/app/core/config.py` and `backend/app/main.py`:

- **Startup Secret Validation**: Setting `APP_ENV=production` or `APP_ENV=staging` refuses startup if `SECRET_KEY` matches template prefixes (`dev-only-`, `replace-with-`) or lacks entropy, or if `DEBUG=true` in production.
- **Strict CORS**: Wildcard `*` origins are rejected in staging/production when `allow_credentials=True`.
- **Security Headers & Cache Control**: Every API response includes `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `HSTS` (in production), and `Cache-Control: no-store` on `/api/v1/auth/*`.
- **Auth Rate Limiting**: Redis-backed sliding/fixed-window rate limiting (`AUTH_RATE_LIMIT_MAX_ATTEMPTS`, `AUTH_RATE_LIMIT_WINDOW_SECONDS`) protects `/register`, `/login`, `/refresh`, and `/password-reset/*`.
- **Document Isolation & Serving**: Uploaded files are validated by extension, size (`MAX_UPLOAD_SIZE_MB`), magic bytes / OpenXML archive inspection, stored outside any public static web root inside UUID paths, and streamed only to the owning user with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`.
- **Database Statement Timeout**: PostgreSQL async and sync connections apply `DB_STATEMENT_TIMEOUT_MS` (default `30000 ms`) to prevent runaway queries from exhausting pool slots.

---

## 4. Database Migrations & Backups

- Run pending migrations manually:

  ```bash
  docker compose run --rm migrate
  ```

- PostgreSQL volume backup example:

  ```bash
  docker exec pdiv-postgres pg_dump -U pdiv_user -d pdiv_db -Fc > pdiv_backup_$(date +%Y%m%d).dump
  ```

- Back up `pdiv_uploads` alongside PostgreSQL dumps so stored original document files stay consistent with rows in `documents`.

---

## 5. CI/CD Pipeline

The GitHub Actions workflow at `.github/workflows/ci.yml` executes four verification stages on every push/PR:
1. `backend-lint-and-tests`: Ruff lint + Alembic migrations + full Pytest suite (unit, DB integration, security, analytics, and RAG evaluation benchmark) against live `pgvector:pg16` and `redis:7-alpine`.
2. `frontend-build-and-vitest`: TypeScript `tsc --noEmit`, `vite build`, and Vitest suite.
3. `docker-compose-validate`: Validates `docker-compose.yml` schema and builds both backend and frontend Docker images.
4. `e2e-playwright`: Runs live end-to-end browser flows in headless Chromium against PostgreSQL + FastAPI + Vite.
