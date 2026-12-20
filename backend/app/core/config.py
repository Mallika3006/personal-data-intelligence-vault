"""Application configuration loaded from environment variables via Pydantic BaseSettings."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Resolve repository root (.../PERSONAL DATA INTELLIGENCE VAULT)
_BACKEND_DIR = Path(__file__).resolve().parents[2]
_REPO_ROOT = _BACKEND_DIR.parent


class Settings(BaseSettings):
    """Typed runtime settings for API server, database, Redis, security, and AI/RAG."""

    model_config = SettingsConfigDict(
        env_file=(str(_REPO_ROOT / ".env"), str(_BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Application ---
    app_name: str = "Personal Data Intelligence Vault"
    app_version: str = "0.2.0"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    api_v1_prefix: str = "/api/v1"
    secret_key: str = Field(
        default="dev-only-insecure-secret-key-change-before-production-0123456789",
        min_length=32,
    )
    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://localhost:3000"]
    )

    # --- Logging ---
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["json", "console"] = "json"

    # --- Database (PostgreSQL + pgvector) ---
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "pdiv_db"
    postgres_user: str = "pdiv_user"
    postgres_password: str = "pdiv_password"
    database_url: str | None = None
    database_url_sync: str | None = None
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_statement_timeout_ms: int = 30000
    db_echo: bool = False

    # --- Redis & Celery ---
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"

    # --- Authentication & Security ---
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    password_reset_expire_minutes: int = 30
    auth_rate_limit_enabled: bool = True
    auth_rate_limit_max_attempts: int = 30
    auth_rate_limit_window_seconds: int = 60
    max_upload_size_mb: int = 25
    allowed_upload_extensions: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [".pdf", ".docx", ".txt", ".md"]
    )
    upload_storage_dir: Path = Field(default=_BACKEND_DIR / "storage" / "uploads")

    # --- AI & RAG ---
    embedding_model_name: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384
    embedding_device: str = "cpu"
    chunk_target_tokens: int = 700
    chunk_overlap_tokens: int = 100
    openai_api_key: str = ""
    openai_chat_model: str = "gpt-4o-mini"
    openai_temperature: float = 0.1
    openai_max_tokens: int = 1024
    openai_timeout_seconds: float = 30.0
    openai_max_retries: int = 2
    vector_top_k: int = 20
    keyword_top_k: int = 20
    hybrid_top_k: int = 12
    rerank_top_k: int = 6
    rrf_k: int = 60
    rag_min_evidence_vector_score: float = 0.55
    rag_max_context_tokens: int = 3500

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                import json

                return json.loads(stripped)
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        return value

    @field_validator("allowed_upload_extensions", mode="before")
    @classmethod
    def _parse_extensions(cls, value: object) -> object:
        if isinstance(value, str):
            return [
                ext.strip().lower() if ext.strip().startswith(".") else f".{ext.strip().lower()}"
                for ext in value.split(",")
                if ext.strip()
            ]
        return value

    @field_validator("openai_api_key", mode="before")
    @classmethod
    def _clean_openai_api_key(cls, value: object) -> str:
        if value is None:
            return ""
        text = str(value).strip()
        if len(text) >= 2 and (
            (text.startswith('"') and text.endswith('"'))
            or (text.startswith("'") and text.endswith("'"))
        ):
            text = text[1:-1].strip()
        return text

    @field_validator("openai_chat_model", mode="before")
    @classmethod
    def _clean_openai_model(cls, value: object) -> str:
        text = str(value or "").strip()
        if not text:
            raise ValueError("OPENAI_CHAT_MODEL cannot be empty.")
        return text

    @property
    def is_openai_configured(self) -> bool:
        """Return True only if OPENAI_API_KEY is non-empty and non-placeholder."""
        key = (self.openai_api_key or "").strip()
        if not key:
            return False
        lowered = key.lower()
        placeholder_prefixes = (
            "sk-replace",
            "your-",
            "replace-",
            "placeholder",
            "changeme",
            "<your",
        )
        return not (lowered.startswith(placeholder_prefixes) or lowered in {"none", "null"})

    @field_validator("upload_storage_dir", mode="before")
    @classmethod
    def _resolve_upload_dir(cls, value: object) -> Path:
        path = Path(str(value))
        if not path.is_absolute():
            return (_REPO_ROOT / path).resolve()
        return path.resolve()

    @model_validator(mode="after")
    def _validate_production_security(self) -> Self:
        if self.app_env in {"staging", "production"}:
            lowered = self.secret_key.lower()
            if (
                lowered.startswith("dev-only-")
                or "replace-with-" in lowered
                or len(set(self.secret_key)) < 12
            ):
                raise ValueError(
                    "SECRET_KEY must be replaced with a cryptographically random value in "
                    f"{self.app_env} environments."
                )
            if "*" in self.cors_origins:
                raise ValueError(
                    "Wildcard '*' is not allowed in CORS_ORIGINS when credentials are enabled."
                )
            if self.app_env == "production" and self.debug:
                raise ValueError("DEBUG must be false when APP_ENV=production.")
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def async_database_url(self) -> str:
        """Async SQLAlchemy URL using asyncpg."""
        if self.database_url:
            return self.database_url
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def sync_database_url(self) -> str:
        """Sync SQLAlchemy URL using psycopg (for Alembic and Celery)."""
        if self.database_url_sync:
            return self.database_url_sync
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
