"""ToolRegistry integration for explicit vision inspection."""

from typing import Any

from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult, ToolStatus
from mars.tools.registry import ToolRegistry
from mars.vision.service import VisionService, VisionValidationError


class InspectScreenTool(Tool):
    name = "inspect_screen"
    description = "Analyze one explicitly requested screen capture."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"prompt": {"type": "string"}}}

    def __init__(self, service: VisionService) -> None:
        self.service = service

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        try:
            result = self.service.inspect_screen(arguments.get("prompt", "Describe the visible content."))
        except VisionValidationError as error:
            return ToolResult.failure_result(self.name, ToolStatus.VALIDATION_FAILURE, str(error))
        if not result.success:
            return ToolResult.failure_result(self.name, ToolStatus.FAILURE, result.error or "Vision analysis failed")
        return ToolResult.success_result(self.name, {
            "summary": result.summary,
            "detected_text": result.detected_text,
            "detected_elements": result.detected_elements,
            "confidence": result.confidence,
            "warnings": result.warnings,
            "provider": result.provider,
            "metadata": result.metadata,
        })


class DescribeScreenTool(InspectScreenTool):
    name = "describe_screen"
    description = "Describe one explicitly requested screen capture as untrusted analysis."


def register_vision_tools(registry: ToolRegistry, service: VisionService) -> ToolRegistry:
    registry.register(InspectScreenTool(service))
    registry.register(DescribeScreenTool(service))
    return registry
