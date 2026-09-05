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
        if not isinstance(application, str) or application.lower() not in self.applications:
            raise PermissionError("Application is not allowlisted")
        if os.name != "nt":
            raise RuntimeError("Application launching is available only on Windows")
        os.startfile(application)  # type: ignore[attr-defined]
        return ToolResult.success_result(self.name, {"launched": application})
