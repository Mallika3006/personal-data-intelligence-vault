"""Unit tests for OpenAI configuration detection, initialization, and classified error handling."""

from unittest.mock import AsyncMock

import httpx
import openai
import pytest
from app.ai.llm import get_openai_chat_client, redact_openai_secrets
from app.core.config import Settings
from app.core.exceptions import (
    ExternalServiceError,
    RateLimitError,
    ServiceUnavailableError,
)
from app.main import create_app
from app.rag.qa_engine import RAGEngine
from app.services.intelligence_service import IntelligenceService
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI


def _http_request() -> httpx.Request:
    return httpx.Request("POST", "https://api.openai.com/v1/chat/completions")


def _http_response(status_code: int) -> httpx.Response:
    return httpx.Response(status_code=status_code, request=_http_request())


def test_openai_key_normalization_and_placeholder_detection(tmp_path) -> None:
    empty_settings = Settings(app_env="test", upload_storage_dir=tmp_path, openai_api_key="   ")
    assert empty_settings.is_openai_configured is False

    placeholder_settings = Settings(
        app_env="test",
        upload_storage_dir=tmp_path,
        openai_api_key='"sk-replace-with-your-openai-key"',
    )
    assert placeholder_settings.openai_api_key == "sk-replace-with-your-openai-key"
    assert placeholder_settings.is_openai_configured is False

    valid_settings = Settings(
        app_env="test",
        upload_storage_dir=tmp_path,
        openai_api_key='  "sk-proj-syntheticTestKeyValue123456"  ',
        openai_chat_model="gpt-4o-mini",
    )
    assert valid_settings.openai_api_key == "sk-proj-syntheticTestKeyValue123456"
    assert valid_settings.is_openai_configured is True


def test_openai_client_initialization_standard_and_reasoning_models(tmp_path) -> None:
    std_settings = Settings(
        app_env="test",
        upload_storage_dir=tmp_path,
        openai_api_key="sk-proj-syntheticTestKeyValue123456",
        openai_chat_model="gpt-4o-mini",
        openai_temperature=0.2,
    )
    client_std = get_openai_chat_client(std_settings)
    lc_std = client_std._get_client()
    assert lc_std.model_name == "gpt-4o-mini"
    assert lc_std.temperature == 0.2

    reasoning_settings = Settings(
        app_env="test",
        upload_storage_dir=tmp_path,
        openai_api_key="sk-proj-syntheticTestKeyValue123456",
        openai_chat_model="o3-mini",
        openai_temperature=0.2,
    )
    client_reasoning = get_openai_chat_client(reasoning_settings)
    lc_reasoning = client_reasoning._get_client()
    assert lc_reasoning.model_name == "o3-mini"
    assert lc_reasoning.temperature is None


def test_secret_redaction_strips_key_substrings() -> None:
    leaked = "Incorrect API key provided: sk-proj-abc123XYZ999 inside Authorization header."
    sanitized = redact_openai_secrets(leaked)
    assert "sk-proj-abc123XYZ999" not in sanitized
    assert "[REDACTED_SECRET]" in sanitized


@pytest.mark.asyncio
async def test_openai_error_classification_and_missing_key(tmp_path, monkeypatch) -> None:
    missing = Settings(app_env="test", upload_storage_dir=tmp_path, openai_api_key="")
    with pytest.raises(ServiceUnavailableError) as missing_exc:
        await get_openai_chat_client(missing).generate([HumanMessage(content="hi")])
    assert missing_exc.value.code == "OPENAI_NOT_CONFIGURED"

    configured = Settings(
        app_env="test",
        upload_storage_dir=tmp_path,
        openai_api_key="sk-proj-syntheticSecret987654",
        openai_chat_model="gpt-4o-mini",
        openai_timeout_seconds=12.0,
    )
    client = get_openai_chat_client(configured)
    client._get_client()

    cases: list[tuple[Exception, type[Exception], str]] = [
        (
            openai.AuthenticationError(
                message="Invalid key sk-proj-syntheticSecret987654",
                response=_http_response(401),
                body={"error": {"code": "invalid_api_key"}},
            ),
            ExternalServiceError,
            "OPENAI_INVALID_API_KEY",
        ),
        (
            openai.RateLimitError(
                message="You exceeded your current quota, please check your plan and billing.",
                response=_http_response(429),
                body={"error": {"code": "insufficient_quota"}},
            ),
            ExternalServiceError,
            "OPENAI_INSUFFICIENT_CREDITS",
        ),
        (
            openai.RateLimitError(
                message="Rate limit reached for requests per min.",
                response=_http_response(429),
                body={"error": {"code": "rate_limit_exceeded"}},
            ),
            RateLimitError,
            "OPENAI_RATE_LIMIT",
        ),
        (
            openai.NotFoundError(
                message="The model 'gpt-4o-mini' does not exist.",
                response=_http_response(404),
                body={"error": {"code": "model_not_found"}},
            ),
            ExternalServiceError,
            "OPENAI_MODEL_UNAVAILABLE",
        ),
        (
            openai.APITimeoutError(request=_http_request()),
            ExternalServiceError,
            "OPENAI_TIMEOUT",
        ),
        (
            openai.APIConnectionError(request=_http_request()),
            ExternalServiceError,
            "OPENAI_NETWORK_ERROR",
        ),
    ]

    for raised_exc, expected_type, expected_code in cases:
        monkeypatch.setattr(ChatOpenAI, "ainvoke", AsyncMock(side_effect=raised_exc))
        with pytest.raises(expected_type) as exc_info:
            await client.generate([HumanMessage(content="Summarize")])
        assert exc_info.value.code == expected_code
        assert "sk-proj-syntheticSecret987654" not in str(exc_info.value)


@pytest.mark.asyncio
async def test_health_ai_diagnostics_and_service_wiring(tmp_path) -> None:
    dummy_session = AsyncMock()
    settings_unconfigured = Settings(
        app_env="test",
        upload_storage_dir=tmp_path,
        openai_api_key="",
    )
    intl = IntelligenceService(session=dummy_session, settings=settings_unconfigured)
    rag = RAGEngine(session=dummy_session, settings=settings_unconfigured)
    assert intl.ai.llm.settings is settings_unconfigured
    assert rag.llm.settings is settings_unconfigured

    app_off = create_app(settings=settings_unconfigured)
    async with AsyncClient(transport=ASGITransport(app=app_off), base_url="http://test") as client:
        res_off = await client.get("/api/v1/health/ai")
        assert res_off.status_code == 200
        assert res_off.json()["openai_configured"] is False

    settings_on = Settings(
        app_env="test",
        upload_storage_dir=tmp_path,
        openai_api_key="sk-proj-syntheticSecret987654",
    )
    app_on = create_app(settings=settings_on)
    async with AsyncClient(transport=ASGITransport(app=app_on), base_url="http://test") as client:
        res_on = await client.get("/api/v1/health/ai")
        assert res_on.status_code == 200
        body = res_on.json()
        assert body["openai_configured"] is True
        assert body["openai_model"] == "gpt-4o-mini"
        assert "sk-proj-" not in res_on.text
