"""Local HTTP LLM provider (Ollama's OpenAI-compatible endpoint by default)."""

from mars.llm.openai_compatible import OpenAICompatibleLLMProvider


class LocalLLMProvider(OpenAICompatibleLLMProvider):
    """A real provider that only talks to a configured local HTTP runtime."""

    name = "local"
