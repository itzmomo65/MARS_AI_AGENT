"""Local HTTP LLM provider (Ollama's OpenAI-compatible endpoint by default)."""

from mars.llm.openai_compatible import OpenAICompatibleLLMProvider


class LocalLLMProvider(OpenAICompatibleLLMProvider):
    """A real provider that only talks to a configured local HTTP runtime."""

    name = "local"

    def __init__(self, **kwargs):
        # Use Ollama's native endpoint for local conversations so Qwen can
        # disable hidden reasoning. Tool-enabled requests still use the
        # OpenAI-compatible path in the base provider.
        kwargs["native_ollama"] = True
        super().__init__(**kwargs)
