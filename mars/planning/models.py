"""Provider-independent plan representations."""

from dataclasses import dataclass, field
import json
import re
from typing import Any

from mars.tools.base import PermissionLevel


_STEP_ID = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class PlanStep:
    step_id: str
    tool_name: str
    arguments: dict[str, Any]
    reason: str = ""
    depends_on: tuple[str, ...] = ()
    expected_result: str = ""
    permission: PermissionLevel | None = None

    def __post_init__(self) -> None:
        if self.permission is not None and not isinstance(self.permission, PermissionLevel):
            object.__setattr__(self, "permission", PermissionLevel(self.permission))

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "PlanStep":
        if not isinstance(value, dict):
            raise ValueError("Plan step must be an object")
        step_id = value.get("step_id")
        tool_name = value.get("tool_name")
        arguments = value.get("arguments", {})
        if not isinstance(step_id, str) or not _STEP_ID.fullmatch(step_id):
            raise ValueError("Plan step_id is invalid")
        if not isinstance(tool_name, str) or not tool_name:
            raise ValueError("Plan tool_name is required")
        if not isinstance(arguments, dict):
            raise ValueError("Plan arguments must be an object")
        dependencies = value.get("depends_on", ())
        if not isinstance(dependencies, (list, tuple)) or not all(isinstance(item, str) for item in dependencies):
            raise ValueError("Plan dependencies must be string IDs")
        permission = value.get("permission")
        return cls(
            step_id=step_id,
            tool_name=tool_name,
            arguments=arguments,
            reason=str(value.get("reason", "")),
            depends_on=tuple(dependencies),
            expected_result=str(value.get("expected_result", "")),
            permission=PermissionLevel(permission) if permission else None,
        )


@dataclass(frozen=True)
class Plan:
    steps: tuple[PlanStep, ...]
    status: str = "awaiting_execution"
    purpose: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "Plan":
        if not isinstance(value, dict) or not isinstance(value.get("steps"), list):
            raise ValueError("Plan must contain a steps array")
        return cls(
            steps=tuple(PlanStep.from_dict(step) for step in value["steps"]),
            status=str(value.get("status", "awaiting_execution")),
            purpose=str(value.get("purpose", "")),
            metadata=value.get("metadata", {}),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "purpose": self.purpose,
            "status": self.status,
            "metadata": self.metadata,
            "steps": [
                {
                    "step_id": step.step_id,
                    "tool_name": step.tool_name,
                    "arguments": step.arguments,
                    "reason": step.reason,
                    "depends_on": list(step.depends_on),
                    "expected_result": step.expected_result,
                    "permission": step.permission.value if step.permission else None,
                }
                for step in self.steps
            ],
        }

    def payload_size(self) -> int:
        return len(json.dumps(self.as_dict(), separators=(",", ":")))
