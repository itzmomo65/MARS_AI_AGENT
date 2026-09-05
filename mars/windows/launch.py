"""Allowlisted, attended application launching without shell interpretation."""

from pathlib import Path
import os

from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult


class LaunchApplicationTool(Tool):
    name = "launch_application"
    description = "Launch one configured application by allowlisted name."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"application": {"type": "string"}}, "required": ["application"]}

    def __init__(self, applications: frozenset[str]) -> None:
        self.applications = frozenset(item.lower() for item in applications)

    def execute(self, arguments: dict[str, object], context: ToolContext) -> ToolResult:
        application = arguments["application"]
        if not isinstance(application, str) or not application.strip():
            raise PermissionError("Application is not allowlisted")
        normalized = application.strip().lower()
        # The allowlist consists of application identities, never arbitrary
        # command lines or paths.  os.startfile receives only a preconfigured
        # literal and no shell is involved.
        if normalized not in self.applications or any(mark in application for mark in ("/", "\\", "\"", "'", "\n", "\r")):
            raise PermissionError("Application is not allowlisted")
        if os.name != "nt":
            raise RuntimeError("Application launching is available only on Windows")
        os.startfile(application.strip())  # type: ignore[attr-defined]
        return ToolResult.success_result(self.name, {"launched": normalized})

    def confirmation_metadata(self, arguments: dict[str, object]) -> dict[str, object]:
        return {"operation": self.name, "target": arguments.get("application"), "reason": self.description, "risk": "This starts an approved local application."}
