import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from mars.config import Settings
from mars.core.agent import MARSAgent
from mars.llm.factory import create_llm_provider
from mars.llm.openai_compatible import OpenAICompatibleLLMProvider
from mars.llm.provider import (
    LLMAuthenticationError,
    LLMConfigurationError,
    LLMConnectionError,
    LLMMalformedResponseError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMProvider,
)
from mars.models import ChatRequest, ChatResponse, Message, Role
from mars.tools.builtin import create_default_registry


class FakeResponse:
    def __init__(self, payload: object) -> None:
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self.payload


class RecordingProvider(LLMProvider):
    name = "recording"
    model = "recording-v1"

    def __init__(self) -> None:
        self.requests: list[ChatRequest] = []

    def generate(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return ChatResponse(
            message=Message(Role.ASSISTANT, f"reply {len(self.requests)}"),
            provider=self.name,
            model=self.model,
        )


class PhaseFourLLMTests(unittest.TestCase):
    def provider(self, **overrides: object) -> OpenAICompatibleLLMProvider:
        values: dict[str, object] = {
            "model": "test-model",
            "base_url": "http://localhost:11434/v1",
            "api_key": "fixture-value-that-must-not-leak",
        }
        values.update(overrides)
        return OpenAICompatibleLLMProvider(**values)

    def request(self) -> ChatRequest:
        return ChatRequest(
            messages=(Message(Role.USER, "hello"),),
            system_prompt="You are MARS.",
            available_tools=(
                {
                    "name": "echo",
                    "description": "Echo a message",
                    "input_schema": {"type": "object"},
                },
            ),
        )

    def test_settings_and_provider_selection(self) -> None:
        with patch.dict(
            os.environ,
            {
                "MARS_LLM_PROVIDER": "openai_compatible",
                "MARS_LLM_MODEL": "local-model",
                "MARS_LLM_BASE_URL": "http://localhost:11434/v1",
                "MARS_LLM_TIMEOUT": "12",
                "MARS_LLM_TEMPERATURE": "0.5",
            },
            clear=False,
        ):
            settings = Settings.from_environment()
        provider = create_llm_provider(settings)
        self.assertIsInstance(provider, OpenAICompatibleLLMProvider)
        self.assertEqual(provider.model, "local-model")
        self.assertEqual(provider.timeout, 12.0)

        self.assertEqual(create_llm_provider(Settings(llm_provider="mock")).name, "mock")

    def test_invalid_and_missing_configuration(self) -> None:
        with self.assertRaises(LLMConfigurationError):
            OpenAICompatibleLLMProvider(model="", base_url="http://localhost")
        with self.assertRaises(LLMConfigurationError):
            OpenAICompatibleLLMProvider(model="model", base_url="not-a-url")
        with self.assertRaises(LLMConfigurationError):
            OpenAICompatibleLLMProvider(
                model="model",
                base_url="http://localhost",
                require_api_key=True,
            )
        with self.assertRaises(LLMConfigurationError):
            create_llm_provider(Settings(llm_provider="openai_compatible"))

    def test_successful_response_and_request_shape(self) -> None:
        response_payload = {
            "id": "response-id",
            "model": "served-model",
            "choices": [{"message": {"role": "assistant", "content": "Hello"}}],
            "usage": {"total_tokens": 3},
        }
        captured: dict[str, object] = {}

        def fake_urlopen(request: object, timeout: float) -> FakeResponse:
            captured["request"] = request
            captured["timeout"] = timeout
            return FakeResponse(response_payload)

        with patch("mars.llm.openai_compatible.urlopen", fake_urlopen):
            response = self.provider().generate(self.request())
        request = captured["request"]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(response.message.content, "Hello")
        self.assertEqual(response.usage["total_tokens"], 3)
        self.assertEqual(payload["messages"][0]["role"], "system")
        self.assertEqual(payload["messages"][1]["content"], "hello")
        self.assertEqual(payload["tools"][0]["function"]["name"], "echo")
        self.assertTrue(request.headers["Authorization"].endswith("fixture-value-that-must-not-leak"))

    def test_provider_failure_mapping(self) -> None:
        cases = (
            (TimeoutError(), LLMTimeoutError),
            (URLError("offline"), LLMConnectionError),
            (HTTPError("http://localhost", 401, "unauthorized", {}, None), LLMAuthenticationError),
            (HTTPError("http://localhost", 429, "limited", {}, None), LLMRateLimitError),
        )
        for failure, expected in cases:
            with self.subTest(expected=expected.__name__):
                with patch("mars.llm.openai_compatible.urlopen", side_effect=failure):
                    with self.assertRaises(expected) as raised:
                        self.provider().generate(self.request())
                self.assertNotIn("fixture-value-that-must-not-leak", str(raised.exception))

    def test_malformed_response_and_secret_redaction(self) -> None:
        with patch(
            "mars.llm.openai_compatible.urlopen",
            return_value=FakeResponse({"choices": []}),
        ):
            with self.assertRaises(LLMMalformedResponseError):
                self.provider().generate(self.request())

        with patch("mars.llm.openai_compatible.urlopen", side_effect=OSError("network")):
            with self.assertRaises(LLMConnectionError) as raised:
                self.provider().generate(self.request())
        self.assertNotIn("fixture-value-that-must-not-leak", str(raised.exception))

    def test_agent_conversation_and_tool_context(self) -> None:
        provider = RecordingProvider()
        agent = MARSAgent(provider, create_default_registry())
        self.assertEqual(agent.chat("first").message.content, "reply 1")
        self.assertEqual(agent.chat("second").message.content, "reply 2")
        self.assertEqual(len(provider.requests), 2)
        self.assertEqual([message.content for message in provider.requests[1].messages], ["first", "reply 1", "second"])
        self.assertEqual(provider.requests[1].system_prompt, agent.conversation.system_prompt)
        self.assertEqual(provider.requests[1].available_tools[0]["name"], "echo")

    def test_cli_mock_mode_and_real_configuration_failure(self) -> None:
        root = Path(__file__).parents[1]
        environment = dict(os.environ)
        environment["MARS_LLM_PROVIDER"] = "mock"
        mock_run = subprocess.run(
            [sys.executable, "-m", "mars", "--message", "hello"],
            cwd=root,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(mock_run.returncode, 0, mock_run.stderr)
        self.assertIn("Mock response: hello", mock_run.stdout)

        environment["MARS_LLM_PROVIDER"] = "openai_compatible"
        environment.pop("MARS_LLM_BASE_URL", None)
        environment.pop("MARS_LLM_API_KEY", None)
        failed_run = subprocess.run(
            [sys.executable, "-m", "mars", "--message", "hello"],
            cwd=root,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(failed_run.returncode, 2)
        self.assertIn("MARS_LLM_BASE_URL is required", failed_run.stderr)
        self.assertNotIn("API", failed_run.stderr)


if __name__ == "__main__":
    unittest.main()
