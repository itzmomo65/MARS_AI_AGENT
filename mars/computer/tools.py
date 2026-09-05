"""Registered tools for attended computer interaction."""

from typing import Any

from mars.computer.adapters import ComputerInteraction
from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult
from mars.tools.registry import ToolRegistry


class ActiveWindowComputerTool(Tool):
    name = "inspect_active_window"
    description = "Inspect the active window through UI Automation."
    input_schema = {"type": "object", "properties": {}}

    def __init__(self, interaction: ComputerInteraction) -> None:
        self.interaction = interaction

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.interaction.active_window())


class InspectUiElementTool(Tool):
    name = "inspect_ui_element"
    description = "Inspect one supported UI element in the active approved application."
    input_schema = {"type": "object", "properties": {"identifier": {"type": "string"}}, "required": ["identifier"]}

    def __init__(self, interaction: ComputerInteraction) -> None:
        self.interaction = interaction

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.interaction.inspect_element(arguments["identifier"]))


class ListApprovedApplicationsTool(Tool):
    name = "list_approved_applications"
    description = "List configured application identifiers approved for local control."
    input_schema = {"type": "object", "properties": {}}

    def __init__(self, interaction: ComputerInteraction) -> None:
        self.interaction = interaction

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, {"applications": sorted(self.interaction.allowed_applications)})


class InvokeUiElementTool(Tool):
    name = "invoke_ui_element"
    description = "Invoke one identified UI element."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"identifier": {"type": "string"}, "action": {"type": "string"}}, "required": ["identifier", "action"]}

    def __init__(self, interaction: ComputerInteraction) -> None:
        self.interaction = interaction

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.interaction.invoke(arguments["identifier"], arguments["action"]))


class EnterTextTool(InvokeUiElementTool):
    name = "enter_ui_text"
    description = "Enter text into one identified UI element."
    input_schema = {"type": "object", "properties": {"identifier": {"type": "string"}, "text": {"type": "string"}}, "required": ["identifier", "text"]}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.interaction.enter_text(arguments["identifier"], arguments["text"]))


class ScreenshotTool(Tool):
    name = "capture_screenshot"
    description = "Capture an ephemeral screenshot through an explicit provider."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"max_bytes": {"type": "integer"}}, "required": ["max_bytes"]}

    def __init__(self, interaction: ComputerInteraction) -> None:
        self.interaction = interaction

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.interaction.screenshot(arguments["max_bytes"]))


class SwitchApplicationTool(Tool):
    """Confirmation-gated application switching for configured application IDs."""
    name = "switch_approved_application"
    description = "Switch to one configured, approved Windows application."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"application": {"type": "string"}}, "required": ["application"]}

    def __init__(self, interaction: ComputerInteraction) -> None:
        self.interaction = interaction

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.interaction.switch_application(arguments["application"]))

    def confirmation_metadata(self, arguments: dict[str, Any]) -> dict[str, Any]:
        return {"operation": self.name, "target": arguments.get("application"), "reason": self.description, "risk": "This changes the focused application."}


def register_computer_tools(registry: ToolRegistry, interaction: ComputerInteraction) -> ToolRegistry:
    for tool in (ActiveWindowComputerTool(interaction), InspectUiElementTool(interaction), ListApprovedApplicationsTool(interaction), InvokeUiElementTool(interaction), EnterTextTool(interaction), ScreenshotTool(interaction), SwitchApplicationTool(interaction)):
        registry.register(tool)
    return registry
