"""Central, explicit routing between local and optional OpenAI providers."""

from enum import StrEnum
from typing import Callable

from mars.config import Settings
from mars.llm.factory import create_local_llm_provider, create_openai_llm_provider
from mars.llm.provider import LLMProvider
from mars.models import ChatRequest, ChatResponse


class ProviderState(StrEnum):
    LOCAL = "LOCAL"
    OPENAI = "OPENAI"


ProviderFactory = Callable[[Settings], LLMProvider]


class ProviderManager(LLMProvider):
    """Routes requests without granting a provider any additional authority.

    The manager contains the *only* switching policy: it begins locally, and
    OpenAI can be selected only by ``connect_openai``.  It delegates only the
    normal ``LLMProvider.generate`` call, so tool validation and permissions
    remain owned by MARS Core and the ToolRegistry.
    """

    name = "provider_manager"
    model = "managed"

    def __init__(
        self,
        settings: Settings,
        *,
        local_factory: ProviderFactory = create_local_llm_provider,
        openai_factory: ProviderFactory = create_openai_llm_provider,
    ) -> None:
        self.settings = settings
        self._local_factory = local_factory
        self._openai_factory = openai_factory
        self._state = ProviderState.LOCAL
        self._providers: dict[ProviderState, LLMProvider] = {}

    @property
    def state(self) -> ProviderState:
        return self._state

    def get_active_provider(self) -> LLMProvider:
        if self._state not in self._providers:
            factory = self._local_factory if self._state is ProviderState.LOCAL else self._openai_factory
            self._providers[self._state] = factory(self.settings)
        return self._providers[self._state]

    def connect_openai(self) -> LLMProvider:
        """Validate OpenAI first, then atomically make it the active provider."""
        provider = self._providers.get(ProviderState.OPENAI)
        if provider is None:
            provider = self._openai_factory(self.settings)
            self._providers[ProviderState.OPENAI] = provider
        self._state = ProviderState.OPENAI
        return provider

    def disconnect_openai(self) -> None:
        """Return to local mode without changing stored configuration."""
        self._state = ProviderState.LOCAL

    def status(self) -> dict[str, str]:
        return {
            "active_provider": self._state.value,
            "local_model": self.settings.local_model or "not configured",
            "openai": "connected" if self._state is ProviderState.OPENAI else "disconnected",
        }

    def handle_owner_command(self, text: str) -> bool:
        """Recognize only the two documented owner commands in one place."""
        normalized = " ".join(text.casefold().replace(",", " ").split())
        if normalized in {"connect to openai", "hey mars connect to openai", "mars connect to openai"}:
            self.connect_openai()
            return True
        if normalized in {"disconnect from openai", "mars disconnect from openai"}:
            self.disconnect_openai()
            return True
        return False

    def generate(self, request: ChatRequest) -> ChatResponse:
        return self.get_active_provider().generate(request)

    def generate_stream(self, request: ChatRequest):
        """Stream from local Ollama; otherwise return the whole reply as one chunk."""
        provider = self.get_active_provider()
        if getattr(provider, "native_ollama", False) and not request.available_tools:
            yield from provider.generate_stream(request)
        else:
            yield provider.generate(request).message.content
