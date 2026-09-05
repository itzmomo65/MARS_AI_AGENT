"""Provider contract for interchangeable language models."""

from abc import ABC, abstractmethod

from mars.models import ChatRequest, ChatResponse


class LLMProviderError(RuntimeError):
    """Base error for provider failures safe to show to users."""


class LLMConfigurationError(LLMProviderError):
    pass


class LLMAuthenticationError(LLMProviderError):
    pass


class LLMTimeoutError(LLMProviderError):
    pass


class LLMConnectionError(LLMProviderError):
    pass


class LLMRateLimitError(LLMProviderError):
    pass


class LLMMalformedResponseError(LLMProviderError):
    pass


class LLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    def generate(self, request: ChatRequest) -> ChatResponse:
        """Generate a response for a structured chat request."""
