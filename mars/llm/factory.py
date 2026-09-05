"""Provider selection without coupling MARS Core to a vendor."""

from mars.config import Settings
from mars.llm.local import LocalLLMProvider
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
    if settings.llm_provider == "local":
        return create_local_llm_provider(settings)
    raise LLMConfigurationError(f"Unsupported LLM provider: {settings.llm_provider}")


def create_local_llm_provider(settings: Settings) -> LLMProvider:
    if not settings.local_model:
        raise LLMConfigurationError("MARS_LOCAL_MODEL is required for the local provider")
    return LocalLLMProvider(
        model=settings.local_model,
        base_url=settings.local_base_url,
        timeout=settings.llm_timeout,
        temperature=settings.llm_temperature,
    )


def create_openai_llm_provider(settings: Settings) -> LLMProvider:
    if not settings.openai_base_url:
        raise LLMConfigurationError("MARS_OPENAI_BASE_URL is required before connecting to OpenAI")
    if not settings.openai_model:
        raise LLMConfigurationError("MARS_OPENAI_MODEL is required before connecting to OpenAI")
    if not settings.openai_api_key:
        raise LLMConfigurationError("MARS_OPENAI_API_KEY is required before connecting to OpenAI")
    return OpenAICompatibleLLMProvider(
        model=settings.openai_model,
        base_url=settings.openai_base_url,
        api_key=settings.openai_api_key,
        timeout=settings.llm_timeout,
        temperature=settings.llm_temperature,
        require_api_key=True,
    )
