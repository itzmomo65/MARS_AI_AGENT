"""Compatibility exports for provider errors."""

from mars.llm.provider import (
    LLMAuthenticationError,
    LLMConnectionError,
    LLMConfigurationError,
    LLMMalformedResponseError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)

__all__ = [
    "LLMAuthenticationError",
    "LLMConnectionError",
    "LLMConfigurationError",
    "LLMMalformedResponseError",
    "LLMProviderError",
    "LLMRateLimitError",
    "LLMTimeoutError",
]
