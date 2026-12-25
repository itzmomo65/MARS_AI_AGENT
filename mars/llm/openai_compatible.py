"""OpenAI-compatible HTTP provider without a vendor SDK dependency."""

from http.client import HTTPException
import json
import logging
from collections.abc import Iterator
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from mars.models import ChatRequest, ChatResponse, Message, Role, ToolCallRequest
from mars.llm.provider import (
    LLMAuthenticationError,
    LLMConnectionError,
    LLMConfigurationError,
    LLMMalformedResponseError,
    LLMProvider,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)

logger = logging.getLogger(__name__)


class OpenAICompatibleLLMProvider(LLMProvider):
    name = "openai_compatible"

    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        api_key: str | None = None,
        timeout: float = 30.0,
        temperature: float = 0.2,
        require_api_key: bool = False,
        native_ollama: bool = False,
    ) -> None:
        self.model = model.strip()
        self.base_url = base_url.strip().rstrip("/")
        self.api_key = api_key.strip() if api_key else None
        self.timeout = timeout
        self.temperature = temperature
        self.native_ollama = native_ollama
        self._validate_configuration(require_api_key)

    def _validate_configuration(self, require_api_key: bool) -> None:
        parsed = urlparse(self.base_url)
        if not self.model:
            raise LLMConfigurationError("LLM model is required")
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise LLMConfigurationError("LLM base URL must be an HTTP or HTTPS URL")
        if self.timeout <= 0:
            raise LLMConfigurationError("LLM timeout must be positive")
        if not 0 <= self.temperature <= 2:
            raise LLMConfigurationError("LLM temperature must be between 0 and 2")
        if require_api_key and not self.api_key:
            raise LLMConfigurationError("LLM API key is required for this provider")

    def generate(self, request: ChatRequest) -> ChatResponse:
        if not request.messages:
            raise ValueError("At least one message is required")
        payload: dict[str, object] = {
            "model": self.model,
            "messages": self._messages(request),
            "temperature": self.temperature,
        }
        if request.available_tools:
            payload["tools"] = [self._tool_definition(tool) for tool in request.available_tools]
        # Ollama's OpenAI-compatible endpoint accepts max_tokens and keeps the
        # model resident between requests. A bounded completion avoids long
        # rambling responses while preserving the configured local model.
        if self.base_url.startswith(("http://localhost", "http://127.0.0.1")):
            payload["max_tokens"] = 1024
            if self.name == "local":
                payload["reasoning_effort"] = "none"
            payload["keep_alive"] = "10m"

        endpoint = self._endpoint()
        if self.native_ollama and self.base_url.startswith(("http://localhost", "http://127.0.0.1")) and not request.available_tools:
            # Ollama's native API exposes Qwen's reasoning switch. The
            # OpenAI-compatible shim otherwise spends several seconds
            # producing hidden reasoning before returning a short answer.
            parsed = urlparse(self.base_url)
            endpoint = f"{parsed.scheme}://{parsed.netloc}/api/chat"
            payload = {
                "model": self.model,
                "messages": self._native_messages(request),
                "stream": False,
                "think": False,
                "keep_alive": "10m",
                "options": {"temperature": self.temperature, "num_predict": 1024},
            }
        body = json.dumps(payload).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        logger.info("LLM request started: provider=%s model=%s", self.name, self.model)
        started = perf_counter()
        try:
            response = urlopen(
                Request(endpoint, data=body, headers=headers, method="POST"),
                timeout=self.timeout,
            )
            with response:
                raw_response = response.read()
        except HTTPError as error:
            if error.code in {401, 403}:
                raise LLMAuthenticationError("LLM authentication failed") from None
            if error.code == 429:
                raise LLMRateLimitError("LLM rate limit reached") from None
            raise LLMProviderError("LLM provider returned an HTTP error") from None
        except TimeoutError as error:
            raise LLMTimeoutError("LLM request timed out") from error
        except (URLError, HTTPException, OSError) as error:
            raise LLMConnectionError("Unable to connect to LLM provider") from error
        except Exception as error:
            raise LLMProviderError("LLM request failed") from error

        elapsed = perf_counter() - started
        logger.info("LLM request completed: provider=%s model=%s latency=%.3fs", self.name, self.model, elapsed)
        return self._response(raw_response)

    def generate_stream(self, request: ChatRequest) -> Iterator[str]:
        """Yield local Ollama text chunks for safe, no-tool experiments.

        This is intentionally opt-in by callers. Tool requests continue to use
        ``generate`` so confirmations and permission boundaries are unchanged.
        """
        if request.available_tools or not self.native_ollama or not self.base_url.startswith(("http://localhost", "http://127.0.0.1")):
            raise LLMConfigurationError("Streaming is limited to no-tool local Ollama requests")
        parsed = urlparse(self.base_url)
        endpoint = f"{parsed.scheme}://{parsed.netloc}/api/chat"
        body = json.dumps({
            "model": self.model,
            "messages": self._native_messages(request),
            "stream": True,
            "think": False,
            "keep_alive": "10m",
            "options": {"temperature": self.temperature, "num_predict": 1024},
        }).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            response = urlopen(Request(endpoint, data=body, headers=headers, method="POST"), timeout=self.timeout)
            with response:
                for line in response:
                    if not line.strip():
                        continue
                    item = json.loads(line.decode("utf-8"))
                    chunk = item.get("message", {}).get("content", "")
                    if isinstance(chunk, str) and chunk:
                        yield chunk
                    if item.get("done"):
                        break
        except (HTTPError, URLError, HTTPException, OSError, TimeoutError, json.JSONDecodeError) as error:
            raise LLMConnectionError("Streaming local LLM request failed") from error

    def _endpoint(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    @staticmethod
    def _messages(request: ChatRequest) -> list[dict[str, object]]:
        messages: list[dict[str, object]] = []
        if request.system_prompt:
            messages.append({"role": "system", "content": request.system_prompt})
        for message in request.messages:
            item: dict[str, object] = {"role": message.role.value, "content": message.content}
            if message.name:
                item["name"] = message.name
            if message.tool_call_id:
                item["tool_call_id"] = message.tool_call_id
            if message.tool_calls:
                item["tool_calls"] = [
                    {
                        "id": call.call_id,
                        "type": "function",
                        "function": {
                            "name": call.tool_name,
                            "arguments": json.dumps(call.arguments),
                        },
                    }
                    for call in message.tool_calls
                ]
            messages.append(item)
        return messages

    @classmethod
    def _native_messages(cls, request: ChatRequest) -> list[dict[str, object]]:
        """Ollama's native API wants tool arguments as objects, not JSON text."""
        messages = cls._messages(request)
        for item in messages:
            for call in item.get("tool_calls", []):
                call["function"]["arguments"] = json.loads(call["function"]["arguments"])
        return messages

    @staticmethod
    def _tool_definition(metadata: dict[str, object]) -> dict[str, object]:
        return {
            "type": "function",
            "function": {
                "name": metadata.get("name"),
                "description": metadata.get("description"),
                "parameters": metadata.get("input_schema", {"type": "object"}),
            },
        }

    def _response(self, raw_response: bytes) -> ChatResponse:
        try:
            payload = json.loads(raw_response.decode("utf-8"))
            if "message" in payload and "choices" not in payload:
                message_payload = payload["message"]
                provider_model = payload.get("model", self.model)
            else:
                choice = payload["choices"][0]
                message_payload = choice["message"]
                provider_model = payload.get("model", self.model)
            content = message_payload.get("content") or ""
            if not isinstance(content, str):
                raise TypeError("content is not text")
            tool_calls = tuple(self._tool_call(item) for item in message_payload.get("tool_calls", []))
        except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
            raise LLMMalformedResponseError("LLM response was malformed") from None
        usage = payload.get("usage", {})
        if not isinstance(usage, dict):
            usage = {}
        return ChatResponse(
            message=Message(Role.ASSISTANT, content, tool_calls=tool_calls),
            provider=self.name,
            model=provider_model,
            usage=usage,
            tool_calls=tool_calls,
        )

    @staticmethod
    def _tool_call(value: object) -> ToolCallRequest:
        try:
            item = value
            function = item["function"]
            arguments = json.loads(function["arguments"])
            if not isinstance(arguments, dict):
                raise TypeError
            return ToolCallRequest(item["id"], function["name"], arguments)
        except (KeyError, TypeError, json.JSONDecodeError):
            raise LLMMalformedResponseError("LLM tool call was malformed") from None
