"""OpenAI-compatible implementation of the LLMClient interface (src/interfaces/llm.py)."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any

import openai

from src.ai.exceptions import LLMProviderError, LLMRateLimitError
from src.ai.interfaces import LLMReply, LLMToolCall

logger = logging.getLogger(__name__)


class OpenAICompatibleClient:
    """Works with any OpenAI-compatible chat-completions API. Groq is the default."""

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        model: str,
        temperature: float = 0.2,
        timeout: float = 30.0,
        max_retries: int = 4,
    ) -> None:
        self.model = model
        self.temperature = temperature
        # The SDK retries connection errors, timeouts, 429 and 5xx with exponential backoff.
        self._client = openai.OpenAI(
            api_key=api_key, base_url=base_url, timeout=timeout, max_retries=max_retries
        )

    def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        allow_tools: bool = True,
    ) -> LLMReply:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto" if allow_tools else "none"

        try:
            response = self._create(kwargs)
        except openai.RateLimitError as exc:
            logger.warning("LLM provider rate limit: %s", exc)
            raise _rate_limit_error(exc) from exc
        except openai.APIError as exc:
            logger.warning("LLM provider error (%s): %s", type(exc).__name__, exc)
            raise LLMProviderError(_user_message(exc)) from exc

        if not response.choices:
            raise LLMProviderError("The AI provider returned an empty answer. Please try again.")
        message = response.choices[0].message
        tool_calls = [
            LLMToolCall(id=tc.id, name=tc.function.name, arguments=tc.function.arguments or "{}")
            for tc in (message.tool_calls or [])
            if tc.type == "function"
        ]
        return LLMReply(content=message.content, tool_calls=tool_calls)

    def _create(self, kwargs: dict[str, Any]) -> Any:
        try:
            return self._client.chat.completions.create(**kwargs)
        except openai.BadRequestError as exc:
            # Some models occasionally produce a malformed tool call, which Groq rejects with
            # code "tool_use_failed". Asking again usually works.
            if _error_code(exc) != "tool_use_failed":
                raise
            logger.info("Model produced an invalid tool call; retrying once")
            return self._client.chat.completions.create(**kwargs)


def _error_code(exc: openai.APIError) -> str | None:
    body = exc.body if isinstance(exc.body, dict) else {}
    error = body.get("error", body) if isinstance(body.get("error", body), dict) else {}
    return error.get("code") or getattr(exc, "code", None)


def _user_message(exc: openai.APIError) -> str:
    """A clear, safe explanation for the API user. Details stay in the server log."""
    if isinstance(exc, openai.APITimeoutError):
        return "The AI provider took too long to answer. Please try again."
    if isinstance(exc, openai.APIConnectionError):
        return "Could not reach the AI provider (network problem). Please check the connection and try again."
    if isinstance(exc, openai.AuthenticationError | openai.PermissionDeniedError):
        return "The AI provider rejected the API key. Check GROQ_API_KEY."
    if isinstance(exc, openai.NotFoundError):
        return "The configured AI model is not available. Check LLM_MODEL."
    if isinstance(exc, openai.BadRequestError) and _error_code(exc) == "tool_use_failed":
        return "The AI could not process that request. Please rephrase it and try again."
    return "The AI provider could not answer. Please try again shortly."


_WAIT_IN_MESSAGE = re.compile(r"try again in\s+(?:(\d+)h)?\s*(?:(\d+)m(?!s))?\s*(?:([\d.]+)s)?", re.I)


def _retry_after_seconds(exc: openai.APIStatusError) -> int | None:
    """Seconds to wait, from the Retry-After header or, failing that, the provider's message."""
    raw = exc.response.headers.get("retry-after") if exc.response is not None else None
    if raw:
        try:
            seconds = int(float(raw))
            if seconds > 0:
                return seconds
        except ValueError:
            pass
    match = _WAIT_IN_MESSAGE.search(str(exc))
    if match and any(match.groups()):
        hours, minutes, secs = (float(g) if g else 0.0 for g in match.groups())
        total = int(hours * 3600 + minutes * 60 + secs + 0.999)
        return total or None
    return None


def _human_duration(seconds: int) -> str:
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours} h {minutes} min"
    if minutes:
        return f"{minutes + (1 if secs >= 30 else 0)} min"
    return f"{secs} s"


def _rate_limit_error(exc: openai.RateLimitError, now: datetime | None = None) -> LLMRateLimitError:
    seconds = _retry_after_seconds(exc)
    if seconds is None:
        return LLMRateLimitError(
            "The AI assistant has reached its usage limit. Please try again in a few minutes."
        )
    retry_at = (now or datetime.now(UTC)) + timedelta(seconds=seconds)
    local = retry_at.astimezone()
    return LLMRateLimitError(
        f"The AI assistant has reached its usage limit. Please try again in about "
        f"{_human_duration(seconds)} (after {local:%H:%M} {local.tzname()}).",
        details={"retry_after_seconds": seconds, "retry_at": retry_at.isoformat(timespec="seconds")},
        headers={"Retry-After": str(seconds)},
    )
