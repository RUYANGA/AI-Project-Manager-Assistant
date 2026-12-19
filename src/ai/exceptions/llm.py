"""Errors about the AI provider."""

from src.common.exceptions import ExternalServiceError, ServiceUnavailableError


class LLMNotConfiguredError(ServiceUnavailableError):
    code = "llm_not_configured"


class LLMProviderError(ExternalServiceError):
    code = "llm_provider_error"


class LLMRateLimitError(ServiceUnavailableError):
    """The AI provider's usage limit was reached. Carries when to retry (Retry-After header + details)."""

    code = "ai_rate_limited"
