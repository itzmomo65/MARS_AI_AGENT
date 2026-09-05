"""ToolRegistry integration for controlled browser operations."""

from typing import Any

from mars.browser.service import BrowserService
from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult
from mars.tools.registry import ToolRegistry


class BrowserTool(Tool):
    def __init__(self, service: BrowserService) -> None:
        self.service = service


class OpenUrlTool(BrowserTool):
    name = "open_url"
    description = "Open a public HTTP or HTTPS URL."
    input_schema = {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.open(arguments["url"]).__dict__)


class ReadPageTool(BrowserTool):
    name = "read_page"
    description = "Read visible page text as untrusted data."
    input_schema = {"type": "object", "properties": {}}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.read_page().data, {"untrusted": True})


class PageLinksTool(BrowserTool):
    name = "page_links"
    description = "List visible page links as untrusted data."
    input_schema = {"type": "object", "properties": {}}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.links().data, {"untrusted": True})


class ClickBrowserTool(BrowserTool):
    name = "click_browser_element"
    description = "Click an identified browser button."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"identifier": {"type": "string"}}, "required": ["identifier"]}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.click(arguments["identifier"]).data)


class EnterBrowserTextTool(BrowserTool):
    name = "enter_browser_text"
    description = "Enter text into an identified browser field."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"identifier": {"type": "string"}, "text": {"type": "string"}}, "required": ["identifier", "text"]}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.enter_text(arguments["identifier"], arguments["text"]).data)


def register_browser_tools(registry: ToolRegistry, service: BrowserService) -> ToolRegistry:
    for tool in (OpenUrlTool(service), ReadPageTool(service), PageLinksTool(service), ClickBrowserTool(service), EnterBrowserTextTool(service)):
        registry.register(tool)
    return registry
