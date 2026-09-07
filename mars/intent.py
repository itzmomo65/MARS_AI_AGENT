"""Small deterministic routing for unambiguous, low-risk desktop requests."""

from __future__ import annotations

import re
from dataclasses import dataclass
from time import perf_counter
from typing import Any

from mars.core.agent import MARSAgent
from mars.tools.base import ToolResult


@dataclass(frozen=True)
class RoutedResponse:
    message: str
    tool: str
    elapsed_seconds: float


class DesktopIntentRouter:
    """Route only obvious requests before an LLM can invent capabilities."""

    _number_words = {"plus": "+", "minus": "-", "times": "*", "multiplied by": "*", "divided by": "/"}

    def __init__(self, agent: MARSAgent) -> None:
        self.agent = agent

    def route(self, text: str) -> RoutedResponse | None:
        normalized = " ".join(text.casefold().strip().split())
        started = perf_counter()
        if normalized in {"open calculator", "launch calculator", "start calculator"}:
            return self._result("launch_application", {"application": "calculator"}, "Calculator opened.", started)
        if normalized in {"open youtube", "launch youtube", "start youtube"}:
            return self._result("open_url", {"url": "https://www.youtube.com"}, "Opened YouTube in your default browser.", started)
        if normalized in {"open browser", "launch browser", "start browser"}:
            return self._result("open_url", {"url": "https://www.google.com"}, "Opened your default browser.", started)
        if normalized in {"what time is it", "what time is it?", "tell me the time", "current time"}:
            result = self.agent.execute_tool("time", {})
            return RoutedResponse(f"The local time is {result.output['iso']}.", "time", perf_counter() - started) if result.success else self._failure(result, started)
        expression = self._arithmetic(normalized)
        if expression is not None:
            result = self.agent.execute_tool("calculator", {"expression": expression})
            return RoutedResponse(f"The answer is {result.output['result']}.", "calculator", perf_counter() - started) if result.success else self._failure(result, started)
        return None

    def _result(self, tool: str, arguments: dict[str, Any], success: str, started: float) -> RoutedResponse:
        result = self.agent.execute_tool(tool, arguments)
        return RoutedResponse(success, tool, perf_counter() - started) if result.success else self._failure(result, started)

    @staticmethod
    def _failure(result: ToolResult, started: float) -> RoutedResponse:
        return RoutedResponse(f"I could not complete that approved action: {result.error}", result.tool_name or "tool", perf_counter() - started)

    def _arithmetic(self, normalized: str) -> str | None:
        candidate = normalized.rstrip("?").replace("what is ", "", 1).replace("calculate ", "", 1)
        for phrase, operator in self._number_words.items():
            candidate = candidate.replace(phrase, operator)
        candidate = re.sub(r"\s+", " ", candidate).strip()
        return candidate if re.fullmatch(r"[0-9. +*/()\-]+", candidate) and any(mark in candidate for mark in "+-*/") else None
