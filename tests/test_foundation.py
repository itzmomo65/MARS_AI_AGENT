import os
import unittest
from unittest.mock import patch

from mars.config import Settings
from mars.core.agent import MARSAgent
from mars.llm.mock import MockLLMProvider
from mars.models import ChatRequest, Message, Role
from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult
from mars.tools.registry import ToolRegistry


class EchoTool(Tool):
    name = "echo"
    description = "Return the provided text"
    input_schema = {"type": "object", "required": ["text"]}

    def execute(self, arguments: dict[str, object], context: ToolContext) -> ToolResult:
        return ToolResult(success=True, output=arguments["text"])


class PrivilegedTool(EchoTool):
    name = "privileged_echo"
    permission_level = PermissionLevel.PRIVILEGED


class FoundationTests(unittest.TestCase):
    def test_mock_provider_returns_structured_response(self) -> None:
        response = MockLLMProvider().generate(
            request=ChatRequest(messages=(Message(Role.USER, "hello"),))
        )
        self.assertEqual(response.message.role, Role.ASSISTANT)
        self.assertEqual(response.message.content, "Mock response: hello")
        self.assertEqual(response.provider, "mock")

    def test_registry_registers_and_validates_tools(self) -> None:
        registry = ToolRegistry()
        registry.register(EchoTool())
        self.assertTrue(registry.has("echo"))
        registry.validate("echo", {"text": "ok"})
        with self.assertRaises(ValueError):
            registry.validate("echo", {})
        with self.assertRaises(ValueError):
            registry.register(EchoTool())

    def test_agent_executes_safe_tool(self) -> None:
        registry = ToolRegistry()
        registry.register(EchoTool())
        result = MARSAgent(MockLLMProvider(), registry).execute_tool("echo", {"text": "ok"})
        self.assertTrue(result.success)
        self.assertEqual(result.output, "ok")

    def test_agent_denies_unapproved_tool(self) -> None:
        registry = ToolRegistry()
        registry.register(PrivilegedTool())
        result = MARSAgent(MockLLMProvider(), registry).execute_tool(
            "privileged_echo", {"text": "blocked"}
        )
        self.assertFalse(result.success)
        self.assertIn("Permission denied", result.error or "")

    def test_agent_can_disable_all_tool_permissions(self) -> None:
        registry = ToolRegistry()
        registry.register(EchoTool())
        result = MARSAgent(
            MockLLMProvider(),
            registry,
            allowed_permissions=frozenset(),
        ).execute_tool("echo", {"text": "blocked"})
        self.assertFalse(result.success)
        self.assertIn("Permission denied", result.error or "")

    def test_settings_read_environment(self) -> None:
        with patch.dict(
            os.environ,
            {
                "MARS_APP_NAME": "Test MARS",
                "MARS_DATA_DIR": "test-data",
                "MARS_ALLOWED_PERMISSIONS": "safe,confirm",
            },
            clear=False,
        ):
            settings = Settings.from_environment()
        self.assertEqual(settings.app_name, "Test MARS")
        self.assertEqual(str(settings.data_dir), "test-data")
        self.assertEqual(
            settings.allowed_permissions,
            frozenset({PermissionLevel.SAFE, PermissionLevel.CONFIRM}),
        )

    def test_agent_rejects_empty_prompt(self) -> None:
        with self.assertRaises(ValueError):
            MARSAgent(MockLLMProvider()).chat(" ")


if __name__ == "__main__":
    unittest.main()
