"""Stable interface for MARS capabilities."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class PermissionLevel(StrEnum):
    SAFE = "safe"
    USER_CONFIRMATION = "user_confirmation"
    PRIVILEGED = "privileged"
    CONFIRM = "user_confirmation"


class ToolStatus(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    UNKNOWN_TOOL = "unknown_tool"
    VALIDATION_FAILURE = "validation_failure"
    PERMISSION_DENIED = "permission_denied"
    CONFIRMATION_REQUIRED = "confirmation_required"


@dataclass(frozen=True)
class ToolContext:
    request_id: str
    metadata: dict[str, Any] = field(default_factory=dict)
    user_context: dict[str, Any] = field(default_factory=dict)
    permission_context: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolResult:
    success: bool
    output: Any = None
    error: str | None = None
    tool_name: str | None = None
    status: ToolStatus | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.status is None:
            object.__setattr__(
                self,
                "status",
                ToolStatus.SUCCESS if self.success else ToolStatus.FAILURE,
            )

    @classmethod
    def success_result(
        cls, tool_name: str, output: Any = None, metadata: dict[str, Any] | None = None
    ) -> "ToolResult":
        return cls(True, output=output, tool_name=tool_name, metadata=metadata or {})

    @classmethod
    def failure_result(
        cls,
        tool_name: str,
        status: ToolStatus,
        error: str,
        metadata: dict[str, Any] | None = None,
    ) -> "ToolResult":
        return cls(
            False,
            error=error,
            tool_name=tool_name,
            status=status,
            metadata=metadata or {},
        )

    def with_tool_name(self, tool_name: str) -> "ToolResult":
        if self.tool_name == tool_name:
            return self
        return ToolResult(
            success=self.success,
            output=self.output,
            error=self.error,
            tool_name=tool_name,
            status=self.status,
            metadata=self.metadata,
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "tool_name": self.tool_name,
            "status": self.status.value if self.status else None,
            "success": self.success,
            "data": self.output,
            "error": self.error,
            "metadata": self.metadata,
        }


class Tool(ABC):
    name: str
    description: str
    version: str = "1.0.0"
    input_schema: dict[str, Any]
    output_schema: dict[str, Any] = {}
    permission_level: PermissionLevel = PermissionLevel.SAFE
    metadata: dict[str, Any] = {}

    def validate_arguments(self, arguments: dict[str, Any]) -> None:
        if not isinstance(arguments, dict):
            raise ValueError("Tool arguments must be an object")
        required = self.input_schema.get("required", [])
        missing = [key for key in required if key not in arguments]
        if missing:
            raise ValueError(f"Missing required arguments: {', '.join(missing)}")
        properties = self.input_schema.get("properties")
        if properties is not None:
            unexpected = sorted(set(arguments) - set(properties))
            if unexpected:
                raise ValueError(f"Unexpected arguments: {', '.join(unexpected)}")
            for name, schema in properties.items():
                if name not in arguments or "type" not in schema:
                    continue
                expected = schema["type"]
                value = arguments[name]
                valid = {
                    "string": isinstance(value, str),
                    "boolean": isinstance(value, bool),
                    "number": isinstance(value, (int, float)) and not isinstance(value, bool),
                    "integer": isinstance(value, int) and not isinstance(value, bool),
                    "object": isinstance(value, dict),
                    "array": isinstance(value, (list, tuple)),
                }.get(expected, True)
                if not valid:
                    raise ValueError(f"Argument '{name}' must be a {expected}")

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "permission": self.permission_level.value,
            "metadata": self.metadata,
        }

    def confirmation_metadata(self, arguments: dict[str, Any]) -> dict[str, Any]:
        target = arguments.get("path") or arguments.get("destination")
        return {
            "operation": self.name,
            "target": target,
            "reason": self.description,
            "risk": "This operation may modify user data.",
        }

    @abstractmethod
    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        """Execute the tool with validated arguments."""
