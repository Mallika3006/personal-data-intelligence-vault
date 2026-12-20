"""Centralized LangChain OpenAI chat client and classified error handling."""

import asyncio
import re
from dataclasses import dataclass
from typing import Protocol

import openai
from langchain_core.messages import BaseMessage
from langchain_openai import ChatOpenAI

from app.core.config import Settings
from app.core.exceptions import (
    ExternalServiceError,
    RateLimitError,
    ServiceUnavailableError,
)
from app.core.logging import get_logger

logger = get_logger(__name__)

_SECRET_PATTERN = re.compile(r"(sk-[A-Za-z0-9_-]{6,}|Bearer\s+[A-Za-z0-9._-]+)")


def redact_openai_secrets(text: str) -> str:
    """Scrub any accidental API key or Bearer token substrings from logs/errors."""
    return _SECRET_PATTERN.sub("[REDACTED_SECRET]", text)


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """Normalized LLM generation output and token usage telemetry."""

    content: str
    model_name: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class ChatLLM(Protocol):
    """Protocol for grounded chat generation backends (live OpenAI or test doubles)."""

    async def generate(self, messages: list[BaseMessage]) -> LLMResponse:
        """Generate a completion from LangChain BaseMessage inputs."""


def _supports_temperature(model_name: str) -> bool:
    lowered = model_name.strip().lower()
    return not lowered.startswith(("o1", "o3", "o4", "gpt-5"))


class OpenAIChatClient:
    """LangChain ChatOpenAI wrapper reading credentials strictly from Settings."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client: ChatOpenAI | None = None

    def _get_client(self) -> ChatOpenAI:
        if not self.settings.is_openai_configured:
            raise ServiceUnavailableError(
                "OpenAI API key is not configured. Set a valid OPENAI_API_KEY in .env or "
                "environment variables and restart the backend.",
                code="OPENAI_NOT_CONFIGURED",
            )
        if self._client is None:
            kwargs: dict[str, object] = {
                "api_key": self.settings.openai_api_key,
                "model": self.settings.openai_chat_model,
                "max_tokens": self.settings.openai_max_tokens,
                "timeout": self.settings.openai_timeout_seconds,
                "max_retries": self.settings.openai_max_retries,
            }
            if _supports_temperature(self.settings.openai_chat_model):
                kwargs["temperature"] = self.settings.openai_temperature
            self._client = ChatOpenAI(**kwargs)
        return self._client

    def _map_exception(self, exc: Exception) -> Exception:
        model = self.settings.openai_chat_model
        raw_message = redact_openai_secrets(str(exc)).lower()
        error_code = getattr(exc, "code", None)
        status_code = getattr(exc, "status_code", None)

        if isinstance(exc, ServiceUnavailableError):
            return exc

        if isinstance(exc, openai.AuthenticationError) or status_code == 401 or (
            error_code == "invalid_api_key"
        ):
            return ExternalServiceError(
                "OpenAI API key was rejected as invalid or revoked. "
                "Verify OPENAI_API_KEY and restart the service.",
                code="OPENAI_INVALID_API_KEY",
            )

        if (
            isinstance(exc, openai.RateLimitError)
            or status_code == 429
            or "rate_limit" in raw_message
        ):
            if (
                error_code == "insufficient_quota"
                or "insufficient_quota" in raw_message
                or "exceeded your current quota" in raw_message
                or "billing" in raw_message
            ):
                return ExternalServiceError(
                    "OpenAI API billing quota is exhausted or account has insufficient credits. "
                    "Check your OpenAI plan and billing settings.",
                    code="OPENAI_INSUFFICIENT_CREDITS",
                )
            return RateLimitError(
                "OpenAI API rate limit exceeded. Please wait briefly and try again.",
                code="OPENAI_RATE_LIMIT",
            )

        if isinstance(exc, (openai.APITimeoutError, TimeoutError, asyncio.TimeoutError)):
            return ExternalServiceError(
                f"OpenAI API request timed out after {self.settings.openai_timeout_seconds:g}s. "
                "Please retry.",
                code="OPENAI_TIMEOUT",
            )

        if isinstance(exc, (openai.APIConnectionError, ConnectionError, OSError)):
            return ExternalServiceError(
                "Network error communicating with OpenAI API. "
                "Verify outbound internet/DNS connectivity.",
                code="OPENAI_NETWORK_ERROR",
            )

        if isinstance(exc, (openai.NotFoundError, openai.PermissionDeniedError)) or (
            isinstance(exc, openai.BadRequestError)
            and ("model" in raw_message or error_code == "model_not_found")
        ):
            return ExternalServiceError(
                f"Configured OpenAI model '{model}' is unavailable or inaccessible "
                "for this API key.",
                code="OPENAI_MODEL_UNAVAILABLE",
            )

        return ExternalServiceError(
            "Upstream OpenAI language model request failed.",
            code="OPENAI_API_ERROR",
        )

    async def generate(self, messages: list[BaseMessage]) -> LLMResponse:
        client = self._get_client()
        try:
            ai_message = await client.ainvoke(messages)
        except Exception as exc:
            mapped = self._map_exception(exc)
            logger.error(
                "OpenAI API invocation failed",
                extra={
                    "model": self.settings.openai_chat_model,
                    "error_type": type(exc).__name__,
                    "mapped_code": getattr(mapped, "code", "OPENAI_API_ERROR"),
                },
            )
            raise mapped from exc

        text = (
            ai_message.content
            if isinstance(ai_message.content, str)
            else str(ai_message.content)
        )
        usage = getattr(ai_message, "usage_metadata", None) or {}
        prompt_tokens = usage.get("input_tokens") if isinstance(usage, dict) else None
        completion_tokens = usage.get("output_tokens") if isinstance(usage, dict) else None

        return LLMResponse(
            content=text.strip(),
            model_name=self.settings.openai_chat_model,
            prompt_tokens=int(prompt_tokens) if prompt_tokens is not None else None,
            completion_tokens=int(completion_tokens) if completion_tokens is not None else None,
        )


def get_openai_chat_client(settings: Settings) -> OpenAIChatClient:
    """Centralized factory for configured OpenAI chat clients."""
    return OpenAIChatClient(settings)
