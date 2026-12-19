"""Provider for the LLM client (cached per configuration)."""

from functools import lru_cache

from src.ai.clients import OpenAICompatibleClient
from src.ai.exceptions import LLMNotConfiguredError
from src.ai.interfaces import LLMClient
from src.core.dependencies import SettingsDep


@lru_cache
def _cached_llm_client(
    api_key: str, base_url: str, model: str, temperature: float, timeout: float, max_retries: int
) -> LLMClient:
    return OpenAICompatibleClient(
        api_key=api_key,
        base_url=base_url,
        model=model,
        temperature=temperature,
        timeout=timeout,
        max_retries=max_retries,
    )


def get_llm_client(settings: SettingsDep) -> LLMClient:
    if settings.groq_api_key is None or not settings.groq_api_key.get_secret_value():
        raise LLMNotConfiguredError(
            "The AI assistant is not configured: set GROQ_API_KEY in the environment."
        )
    return _cached_llm_client(
        settings.groq_api_key.get_secret_value(),
        settings.llm_base_url,
        settings.llm_model,
        settings.llm_temperature,
        settings.llm_timeout_seconds,
        settings.llm_max_retries,
    )
