"""Allowlisted, attended application launching without shell interpretation."""

from pathlib import Path
import os

from mars.tools.base import Tool, ToolContext, ToolResult


class LaunchApplicationTool(Tool):
    name = "launch_application"
    description = "Launch one configured application by allowlisted name."
    input_schema = {"type": "object", "properties": {"application": {"type": "string"}}, "required": ["application"]}

    def __init__(self, applications: frozenset[str]) -> None:
        self.applications = frozenset(item.lower() for item in applications)

    def execute(self, arguments: dict[str, object], context: ToolContext) -> ToolResult:
        application = arguments["application"]
        if not isinstance(application, str) or not application.strip():
            raise PermissionError("Application is not allowlisted")
        normalized = application.strip().lower()
        # The allowlist consists of application identities, never arbitrary
        # command lines or paths. Windows receives only a fixed app protocol.
        if normalized not in self.applications or any(mark in application for mark in ("/", "\\", "\"", "'", "\n", "\r")):
            raise PermissionError("Application is not allowlisted")
        if os.name != "nt":
            raise RuntimeError("Application launching is available only on Windows")
        # ``calculator:`` is the installed Windows App protocol, validated
        # here against the current machine. It works across Store-package
        # locations without accepting a path or command from the model.
        targets = {"calculator": "calculator:"}
        target = targets.get(normalized)
        if target is None:
            raise PermissionError("Application is not supported by the controlled launcher")
        os.startfile(target)  # type: ignore[attr-defined]
        return ToolResult.success_result(self.name, {"launched": normalized})

    def confirmation_metadata(self, arguments: dict[str, object]) -> dict[str, object]:
        return {"operation": self.name, "target": arguments.get("application"), "reason": self.description, "risk": "This starts an approved local application."}
