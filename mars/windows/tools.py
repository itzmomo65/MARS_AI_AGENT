"""ToolRegistry adapters for read-only Windows capabilities."""

from typing import Any

from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult
from mars.tools.registry import ToolRegistry
from mars.windows.agent import WindowsAgent


class WindowsTool(Tool):
    permission_level = PermissionLevel.SAFE

    def __init__(self, agent: WindowsAgent) -> None:
        self.agent = agent


class GetSystemInfoTool(WindowsTool):
    name = "get_system_info"
    description = "Return non-sensitive system information."
    input_schema = {"type": "object", "properties": {}}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.agent.get_system_info())


class GetOsInfoTool(WindowsTool):
    name = "get_os_info"
    description = "Return operating-system information."
    input_schema = {"type": "object", "properties": {}}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.agent.get_os_info())


class ListProcessesTool(WindowsTool):
    name = "list_running_processes"
    description = "List running processes through a read-only adapter."
    input_schema = {"type": "object", "properties": {}}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.agent.list_running_processes())


class ProcessInfoTool(WindowsTool):
    name = "get_process_info"
    description = "Inspect one process through a read-only adapter."
    input_schema = {"type": "object", "properties": {"process_id": {"type": "integer"}}, "required": ["process_id"]}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.agent.get_process_info(arguments["process_id"]))


class ListWindowsTool(WindowsTool):
    name = "list_windows"
    description = "List visible windows through a read-only adapter."
    input_schema = {"type": "object", "properties": {}}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.agent.list_windows())


class ActiveWindowTool(WindowsTool):
    name = "get_active_window"
    description = "Inspect the active window through a read-only adapter."
    input_schema = {"type": "object", "properties": {}}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.agent.get_active_window())


class ClipboardTool(WindowsTool):
    name = "get_clipboard_text"
    description = "Read clipboard text only when clipboard access is enabled."
    input_schema = {"type": "object", "properties": {}}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.agent.get_clipboard_text())


def register_windows_tools(registry: ToolRegistry, agent: WindowsAgent) -> ToolRegistry:
    for tool in (
        GetSystemInfoTool(agent), GetOsInfoTool(agent), ListProcessesTool(agent),
        ProcessInfoTool(agent), ListWindowsTool(agent), ActiveWindowTool(agent),
        ClipboardTool(agent),
    ):
        registry.register(tool)
    return registry
