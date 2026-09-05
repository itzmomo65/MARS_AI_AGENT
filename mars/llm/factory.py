"""Provider selection without coupling MARS Core to a vendor."""

from mars.config import Settings
from mars.llm.mock import MockLLMProvider
from mars.llm.openai_compatible import OpenAICompatibleLLMProvider
from mars.llm.provider import LLMConfigurationError, LLMProvider


def create_llm_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "mock":
        return MockLLMProvider()
    if settings.llm_provider == "openai_compatible":
        if not settings.llm_base_url:
            raise LLMConfigurationError("MARS_LLM_BASE_URL is required for the real provider")
        return OpenAICompatibleLLMProvider(
            model=settings.llm_model,
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            timeout=settings.llm_timeout,
            temperature=settings.llm_temperature,
            require_api_key=settings.llm_require_api_key,
        )
    raise LLMConfigurationError(f"Unsupported LLM provider: {settings.llm_provider}")
