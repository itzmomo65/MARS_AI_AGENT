"""ToolRegistry adapters for the sandboxed filesystem service."""

from typing import Any

from mars.filesystem.service import FilesystemService
from mars.tools.base import PermissionLevel, Tool, ToolContext, ToolResult
from mars.tools.registry import ToolRegistry


class FilesystemTool(Tool):
    permission_level = PermissionLevel.SAFE

    def __init__(self, service: FilesystemService) -> None:
        self.service = service


class ListDirectoryTool(FilesystemTool):
    name = "list_directory"
    description = "List entries inside an allowed directory."
    input_schema = {"type": "object", "properties": {"path": {"type": "string"}}}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.list_directory(arguments.get("path", ".")))


class ReadFileTool(FilesystemTool):
    name = "read_file"
    description = "Read text from a file inside an allowed root."
    input_schema = {"type": "object", "properties": {"path": {"type": "string"}, "encoding": {"type": "string"}}, "required": ["path"]}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.read_file(arguments["path"], arguments.get("encoding", "utf-8")))


class FileInfoTool(FilesystemTool):
    name = "file_info"
    description = "Return non-sensitive information about an allowed path."
    input_schema = {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    }

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.file_info(arguments["path"]))


class CreateFileTool(FilesystemTool):
    name = "create_file"
    description = "Create a new text file inside an allowed root."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}}, "required": ["path"]}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.create_file(arguments["path"], arguments.get("content", "")))


class WriteFileTool(FilesystemTool):
    name = "write_file"
    description = "Write text to a file inside an allowed root."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}, "overwrite": {"type": "boolean"}}, "required": ["path", "content"]}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.write_file(arguments["path"], arguments["content"], overwrite=arguments.get("overwrite", False)))


class CopyFileTool(FilesystemTool):
    name = "copy_file"
    description = "Copy a file inside the allowed roots."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"source": {"type": "string"}, "destination": {"type": "string"}, "overwrite": {"type": "boolean"}}, "required": ["source", "destination"]}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.copy_file(arguments["source"], arguments["destination"], arguments.get("overwrite", False)))


class MoveFileTool(CopyFileTool):
    name = "move_file"
    description = "Move a file inside the allowed roots."

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.move_file(arguments["source"], arguments["destination"], arguments.get("overwrite", False)))


class RenameFileTool(FilesystemTool):
    name = "rename_file"
    description = "Rename a file inside an allowed root."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"path": {"type": "string"}, "new_name": {"type": "string"}}, "required": ["path", "new_name"]}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.rename_file(arguments["path"], arguments["new_name"]))


class DeleteFileTool(FilesystemTool):
    name = "delete_file"
    description = "Delete a file inside an allowed root."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, {"deleted": self.service.delete_file(arguments["path"])})


class CreateDirectoryTool(FilesystemTool):
    name = "create_directory"
    description = "Create a directory inside an allowed root."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    }

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, self.service.create_directory(arguments["path"]))


class DeleteDirectoryTool(FilesystemTool):
    name = "delete_directory"
    description = "Delete an empty directory inside an allowed root."
    permission_level = PermissionLevel.USER_CONFIRMATION
    input_schema = {
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
    }

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        return ToolResult.success_result(self.name, {"deleted": self.service.delete_directory(arguments["path"])})


def register_filesystem_tools(registry: ToolRegistry, service: FilesystemService) -> ToolRegistry:
    tools = (
        ListDirectoryTool(service), ReadFileTool(service), FileInfoTool(service),
        CreateFileTool(service), WriteFileTool(service), CopyFileTool(service),
        MoveFileTool(service), RenameFileTool(service), DeleteFileTool(service),
        CreateDirectoryTool(service), DeleteDirectoryTool(service),
    )
    for tool in tools:
        registry.register(tool)
    return registry
