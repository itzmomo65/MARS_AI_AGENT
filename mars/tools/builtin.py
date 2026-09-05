"""Harmless demonstration tools for Phase 2."""

from __future__ import annotations

import ast
from datetime import datetime
import operator
import platform
import sys
from typing import Any

from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult
from mars.tools.registry import ToolRegistry
from mars.filesystem.service import FilesystemService
from mars.filesystem.tools import register_filesystem_tools
from mars.windows.agent import WindowsAgent
from mars.windows.tools import register_windows_tools
from mars.windows.launch import LaunchApplicationTool
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mars.computer.adapters import ComputerInteraction


class EchoTool(Tool):
    name = "echo"
    description = "Return the supplied message unchanged."
    input_schema = {
        "type": "object",
        "properties": {"message": {"type": "string"}},
        "required": ["message"],
    }
    output_schema = {"type": "string"}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        message = arguments["message"]
        if not isinstance(message, str):
            raise ValueError("message must be a string")
        return ToolResult.success_result(self.name, message)


class CalculatorTool(Tool):
    name = "calculator"
    description = "Evaluate a basic arithmetic expression safely."
    input_schema = {
        "type": "object",
        "properties": {"expression": {"type": "string"}},
        "required": ["expression"],
    }
    output_schema = {"type": "number"}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        expression = arguments["expression"]
        if not isinstance(expression, str) or not expression.strip():
            raise ValueError("expression must be a non-empty string")
        if len(expression) > 200:
            raise ValueError("expression is too long")
        result = self._evaluate(ast.parse(expression, mode="eval").body)
        return ToolResult.success_result(
            self.name,
            {"expression": expression, "result": result},
        )

    def _evaluate(self, node: ast.AST) -> int | float:
        operations = {
            ast.Add: operator.add,
            ast.Sub: operator.sub,
            ast.Mult: operator.mul,
            ast.Div: operator.truediv,
            ast.Mod: operator.mod,
            ast.Pow: operator.pow,
        }
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in operations:
            left = self._evaluate(node.left)
            right = self._evaluate(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("exponent is too large")
            return operations[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = self._evaluate(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        raise ValueError("Only basic arithmetic is supported")


class TimeTool(Tool):
    name = "time"
    description = "Return the current local system time."
    input_schema = {"type": "object", "properties": {}}
    output_schema = {"type": "object"}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        current = datetime.now().astimezone()
        return ToolResult.success_result(
            self.name,
            {"iso": current.isoformat(), "timezone": current.tzname()},
        )


class SystemInfoTool(Tool):
    name = "system_info"
    description = "Return non-sensitive operating system and Python information."
    input_schema = {"type": "object", "properties": {}}
    output_schema = {"type": "object"}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(
            self.name,
            {
                "operating_system": platform.system(),
                "platform": platform.platform(),
                "python_version": sys.version.split()[0],
            },
        )


def create_default_registry(
    filesystem_service: FilesystemService | None = None,
    windows_agent: WindowsAgent | None = None,
    allowed_applications: frozenset[str] = frozenset(),
    computer_interaction: "ComputerInteraction | None" = None,
    vision_service: VisionService | None = None,
    browser_service: BrowserService | None = None,
) -> ToolRegistry:
    registry = ToolRegistry()
    for tool in (EchoTool(), CalculatorTool(), TimeTool(), SystemInfoTool()):
        registry.register(tool)
    if filesystem_service is not None:
        register_filesystem_tools(registry, filesystem_service)
    if windows_agent is not None:
        register_windows_tools(registry, windows_agent)
    if allowed_applications:
        registry.register(LaunchApplicationTool(allowed_applications))
    if computer_interaction is not None:
        # UI automation is always adapter-backed and each mutating tool is
        # still confirmation-gated by ToolRegistry/MARSAgent.
        from mars.computer.tools import register_computer_tools
        register_computer_tools(registry, computer_interaction)
    if vision_service is not None:
        from mars.vision.tools import register_vision_tools
        register_vision_tools(registry, vision_service)
    if browser_service is not None:
        from mars.browser.tools import register_browser_tools
        register_browser_tools(registry, browser_service)
    return registry


__all__ = [
    "CalculatorTool",
    "EchoTool",
    "SystemInfoTool",
    "TimeTool",
    "create_default_registry",
]
