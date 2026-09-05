import json
from pathlib import Path
import subprocess
import sys
import unittest
from typing import Any

from mars.core.agent import MARSAgent
from mars.llm.mock import MockLLMProvider
from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult, ToolStatus
from mars.tools.builtin import (
    CalculatorTool,
    EchoTool,
    SystemInfoTool,
    TimeTool,
    create_default_registry,
)
from mars.tools.registry import ToolRegistry


class ConfirmationTool(Tool):
    name = "needs_confirmation"
    description = "A test tool that requires user approval."
    input_schema = {"type": "object", "properties": {}}
    permission_level = PermissionLevel.USER_CONFIRMATION

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        raise AssertionError("confirmation tool must not execute")


class FailingTool(Tool):
    name = "failing"
    description = "A test tool that raises during execution."
    input_schema = {"type": "object", "properties": {}}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        raise RuntimeError("demonstration failure")


class PhaseTwoToolTests(unittest.TestCase):
    def test_registration_duplicate_and_unregister(self) -> None:
        registry = ToolRegistry()
        tool = EchoTool()
        registry.register(tool)
        with self.assertRaises(ValueError):
            registry.register(tool)
        registry.unregister(tool.name)
        self.assertFalse(registry.has(tool.name))
        with self.assertRaises(KeyError):
            registry.unregister(tool.name)

    def test_lookup_unknown_tool_and_name_validation(self) -> None:
        registry = ToolRegistry()
        self.assertFalse(registry.validate_name("missing"))
        with self.assertRaises(KeyError):
            registry.get("missing")

    def test_listing_metadata_and_discovery(self) -> None:
        registry = create_default_registry()
        self.assertEqual(
            {tool.name for tool in registry.list()},
            {"echo", "calculator", "time", "system_info"},
        )
        metadata = registry.metadata("echo")
        self.assertEqual(metadata["name"], "echo")
        self.assertEqual(metadata["permission"], "safe")
        self.assertIn("input_schema", metadata)
        discovery = registry.discover()
        self.assertEqual(len(discovery), 4)
        self.assertTrue(all("description" in item for item in discovery))

    def test_validation_rejects_missing_and_unexpected_arguments(self) -> None:
        registry = create_default_registry()
        with self.assertRaises(ValueError):
            registry.validate("echo", {})
        with self.assertRaises(ValueError):
            registry.validate("echo", {"message": "ok", "unexpected": True})

    def test_confirmation_and_privileged_permissions(self) -> None:
        registry = ToolRegistry()
        registry.register(ConfirmationTool())
        agent = MARSAgent(MockLLMProvider(), registry)
        confirmation = agent.execute_tool("needs_confirmation", {})
        self.assertEqual(confirmation.status, ToolStatus.CONFIRMATION_REQUIRED)
        self.assertFalse(confirmation.success)

        privileged = EchoTool()
        privileged.name = "privileged_echo"
        privileged.permission_level = PermissionLevel.PRIVILEGED
        registry.register(privileged)
        denied = agent.execute_tool("privileged_echo", {"message": "blocked"})
        self.assertEqual(denied.status, ToolStatus.PERMISSION_DENIED)

    def test_safe_tool_execution_and_unknown_tool(self) -> None:
        agent = MARSAgent(MockLLMProvider(), create_default_registry())
        result = agent.execute_tool("echo", {"message": "hello"})
        self.assertEqual(result.status, ToolStatus.SUCCESS)
        self.assertEqual(result.output, "hello")
        self.assertEqual(result.tool_name, "echo")

        unknown = agent.execute_tool("missing", {})
        self.assertEqual(unknown.status, ToolStatus.UNKNOWN_TOOL)

    def test_tool_validation_and_execution_failures_are_structured(self) -> None:
        registry = ToolRegistry()
        registry.register(EchoTool())
        registry.register(FailingTool())
        agent = MARSAgent(MockLLMProvider(), registry)
        invalid = agent.execute_tool("echo", {"wrong": "value"})
        self.assertEqual(invalid.status, ToolStatus.VALIDATION_FAILURE)
        failed = agent.execute_tool("failing", {})
        self.assertEqual(failed.status, ToolStatus.FAILURE)
        self.assertIn("demonstration failure", failed.error or "")

    def test_builtin_tools(self) -> None:
        agent = MARSAgent(MockLLMProvider(), create_default_registry())
        calculated = agent.execute_tool("calculator", {"expression": "25 + 75 * 2"})
        self.assertEqual(calculated.output["result"], 175)
        unsafe = agent.execute_tool("calculator", {"expression": "__import__('os')"})
        self.assertEqual(unsafe.status, ToolStatus.VALIDATION_FAILURE)
        current_time = agent.execute_tool("time", {})
        self.assertIn("iso", current_time.output)
        system_info = agent.execute_tool("system_info", {})
        self.assertIn("operating_system", system_info.output)
        self.assertIn("python_version", system_info.output)

    def test_result_serialization(self) -> None:
        result = ToolResult.success_result("echo", {"value": 1})
        serialized = json.dumps(result.as_dict())
        self.assertIn('"status": "success"', serialized)
        self.assertEqual(result.as_dict()["tool_name"], "echo")

    def test_cli_tool_demonstration(self) -> None:
        root = Path(__file__).parents[1]
        completed = subprocess.run(
            [sys.executable, "-m", "mars", "tool", "calculate", "25", "+", "75"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn('"status": "success"', completed.stdout)
        self.assertIn('"result": 100', completed.stdout)


if __name__ == "__main__":
    unittest.main()
