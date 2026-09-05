"""Registry for discovering and validating MARS tools."""

from typing import Any

from mars.tools.base import Tool


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def unregister(self, name: str) -> None:
        if name not in self._tools:
            raise KeyError(f"Unknown tool: {name}")
        del self._tools[name]

    def get(self, name: str) -> Tool:
        try:
            return self._tools[name]
        except KeyError as error:
            raise KeyError(f"Unknown tool: {name}") from error

    def has(self, name: str) -> bool:
        return name in self._tools

    def list(self) -> tuple[Tool, ...]:
        return tuple(self._tools.values())

    def validate_name(self, name: str) -> bool:
        return self.has(name)

    def metadata(self, name: str) -> dict[str, Any]:
        return self.get(name).describe()

    def discover(self) -> tuple[dict[str, Any], ...]:
        return tuple(tool.describe() for tool in self._tools.values())

    def validate(self, name: str, arguments: dict[str, Any]) -> None:
        self.get(name).validate_arguments(arguments)
