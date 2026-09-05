"""Validation boundary for model-generated tool calls."""

import json

from mars.models import ToolCallRequest
from mars.tools.base import PermissionLevel
from mars.tools.registry import ToolRegistry


class ToolCallValidationError(ValueError):
    pass


class ToolCallValidator:
    def __init__(self, registry: ToolRegistry, max_argument_size: int = 8192) -> None:
        self.registry = registry
        self.max_argument_size = max_argument_size

    def validate(self, call: ToolCallRequest) -> None:
        if not call.call_id or len(call.call_id) > 128:
            raise ToolCallValidationError("Tool call ID is invalid")
        if not self.registry.has(call.tool_name):
            raise ToolCallValidationError(f"Unknown tool: {call.tool_name}")
        if not isinstance(call.arguments, dict):
            raise ToolCallValidationError("Tool call arguments must be an object")
        if len(json.dumps(call.arguments, separators=(",", ":"))) > self.max_argument_size:
            raise ToolCallValidationError("Tool call arguments exceed the allowed size")
        tool = self.registry.get(call.tool_name)
        try:
            tool.validate_arguments(call.arguments)
        except ValueError as error:
            raise ToolCallValidationError(str(error)) from None
        if tool.permission_level == PermissionLevel.PRIVILEGED:
            raise ToolCallValidationError("Privileged tools are blocked in this phase")
