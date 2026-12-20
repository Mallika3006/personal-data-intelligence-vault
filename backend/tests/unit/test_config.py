"""Unit tests for application configuration."""

from pathlib import Path

from app.core.config import Settings


def test_settings_computes_async_and_sync_urls(tmp_path: Path) -> None:
    settings = Settings(
        postgres_host="db.internal",
        postgres_port=5433,
        postgres_db="vault",
        postgres_user="vault_user",
        postgres_password="secret",
        upload_storage_dir=tmp_path,
    )
    assert settings.async_database_url == "postgresql+asyncpg://vault_user:secret@db.internal:5433/vault"
    assert settings.sync_database_url == "postgresql+psycopg://vault_user:secret@db.internal:5433/vault"


def test_settings_parses_cors_and_extensions_from_strings(tmp_path: Path) -> None:
    settings = Settings(
        cors_origins="http://localhost:5173, https://app.example.com",
        allowed_upload_extensions="pdf, .DOCX, txt, md",
        upload_storage_dir=tmp_path,
    )
    assert settings.cors_origins == ["http://localhost:5173", "https://app.example.com"]
    assert settings.allowed_upload_extensions == [".pdf", ".docx", ".txt", ".md"]


def test_settings_loads_dotenv_comma_separated_extensions(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ALLOWED_UPLOAD_EXTENSIONS=.pdf,.docx,.txt,.md\n"
        'CORS_ORIGINS=["http://localhost:5173"]\n',
        encoding="utf-8",
    )
    settings = Settings(_env_file=env_file, upload_storage_dir=tmp_path)
    assert settings.allowed_upload_extensions == [".pdf", ".docx", ".txt", ".md"]
    assert settings.cors_origins == ["http://localhost:5173"]
