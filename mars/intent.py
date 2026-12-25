"""Small deterministic routing for unambiguous, low-risk desktop requests."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from time import perf_counter
from typing import Any

from mars.core.agent import MARSAgent
from mars.memory.models import MemoryCategory
from mars.tools.base import ToolResult


@dataclass(frozen=True)
class RoutedResponse:
    message: str
    tool: str
    elapsed_seconds: float


class DesktopIntentRouter:
    """Route only obvious requests before an LLM can invent capabilities."""

    _number_words = {"plus": "+", "minus": "-", "times": "*", "multiplied by": "*", "divided by": "/"}
    _current_markers = ("today", "latest", "current", "recent", "this week", "this month", "new release", "breaking", "2026")

    def __init__(self, agent: MARSAgent) -> None:
        self.agent = agent

    def route(self, text: str) -> RoutedResponse | None:
        normalized = " ".join(text.casefold().strip().split())
        started = perf_counter()
        if normalized.startswith("remember that ") or normalized.startswith("remember "):
            content = text.strip().split(" ", 1)[1].strip()
            if content.casefold().startswith("that "):
                content = content[5:].strip()
            try:
                memory = self.agent.remember(content, MemoryCategory.LONG_TERM)
                return RoutedResponse("I remember that.", "memory_save", perf_counter() - started)
            except (ValueError, RuntimeError) as error:
                return RoutedResponse(f"I could not save that memory: {error}", "memory_save", perf_counter() - started)
        if normalized in {"hi", "hello", "hey", "hey mars", "good morning", "good afternoon", "good evening"}:
            return RoutedResponse("Hello. How can I help?", "greeting", perf_counter() - started)
        if normalized.startswith("what do you remember") or normalized.startswith("what do you know about my project"):
            query = text.strip()
            if " about " in normalized:
                query = text.casefold().split(" about ", 1)[1].strip().rstrip("?")
            records = self.agent.recall(query if "about" in normalized else None)
            if not records:
                return RoutedResponse("I do not have a matching saved memory.", "memory_search", perf_counter() - started)
            summary = "; ".join(record.content for record in records[:5])
            return RoutedResponse(f"I found these saved memories: {summary}", "memory_search", perf_counter() - started)
        if any(phrase in normalized for phrase in ("what did we decide", "continue the mars project", "continue fixing", "from our previous session", "yesterday")):
            records = self.agent.recall(" ".join(word for word in normalized.split() if word not in {"what", "did", "we", "decide", "continue", "the", "mars", "project", "from", "our", "previous", "session", "yesterday"}))
            if not records:
                records = self.agent.recall()
            if not records:
                return RoutedResponse("I do not have a matching saved reference.", "memory_search", perf_counter() - started)
            summary = "; ".join(record.content for record in records[:5])
            return RoutedResponse(f"From our saved project context: {summary}", "memory_search", perf_counter() - started)
        if normalized.startswith("forget that ") or normalized.startswith("forget "):
            query = text.strip().split(" ", 1)[1].strip()
            if query.casefold().startswith("that "):
                query = query[5:].strip()
            records = self.agent.recall(query)
            if not records:
                return RoutedResponse("I could not find that saved memory.", "memory_archive", perf_counter() - started)
            self.agent.archive_memory(records[0].id)
            return RoutedResponse("I forgot that memory.", "memory_archive", perf_counter() - started)
        if normalized in {"open calculator", "launch calculator", "start calculator"}:
            return self._result("launch_application", {"application": "calculator"}, "Calculator opened.", started)
        if normalized in {"open youtube", "launch youtube", "start youtube"}:
            return self._result("open_url", {"url": "https://www.youtube.com"}, "Opened YouTube in your default browser.", started)
        if normalized in {"open browser", "launch browser", "start browser"}:
            return self._result("open_url", {"url": "https://www.google.com"}, "Opened your default browser.", started)
        if normalized.startswith(("search the web for ", "search the internet for ", "search online for ")):
            query = re.sub(r"^(?:search the web|search the internet|search online) for\s+", "", text.strip(), flags=re.I)
            return self._web_search(query, started)
        if self._is_current_question(normalized):
            return self._web_search(text.strip(), started)
        if normalized in {"what time is it", "what time is it?", "tell me the time", "current time"}:
            result = self.agent.execute_tool("time", {})
            if not result.success:
                return self._failure(result, started)
            clock = datetime.fromisoformat(result.output["iso"]).strftime("%I:%M %p").lstrip("0")
            return RoutedResponse(f"It's {clock}.", "time", perf_counter() - started)
        expression = self._arithmetic(normalized)
        if expression is not None:
            result = self.agent.execute_tool("calculator", {"expression": expression})
            return RoutedResponse(f"The answer is {result.output['result']}.", "calculator", perf_counter() - started) if result.success else self._failure(result, started)
        return None

    def _is_current_question(self, normalized: str) -> bool:
        topics = ("news", "model", "release", "ai", "technology", "tool", "version", "happened")
        return any(re.search(rf"\b{marker}\b", normalized) for marker in self._current_markers) and any(
            re.search(rf"\b{word}s?\b", normalized) for word in topics
        )

    def route_matches(self, text: str) -> bool:
        """Whether route() would handle this text, without running any action."""
        normalized = " ".join(text.casefold().strip().split())
        prefixes = ("remember ", "what do you remember", "what do you know about my project", "forget ",
                    "search the web for ", "search the internet for ", "search online for ")
        exact = {"hi", "hello", "hey", "hey mars", "good morning", "good afternoon", "good evening",
                 "open calculator", "launch calculator", "start calculator", "open youtube", "launch youtube",
                 "start youtube", "open browser", "launch browser", "start browser", "what time is it",
                 "what time is it?", "tell me the time", "current time"}
        phrases = ("what did we decide", "continue the mars project", "continue fixing", "from our previous session", "yesterday")
        return (normalized.startswith(prefixes) or normalized in exact or any(p in normalized for p in phrases)
                or self._is_current_question(normalized) or self._arithmetic(normalized) is not None)

    def _web_search(self, query: str, started: float) -> RoutedResponse:
        result = self.agent.execute_tool("web_search", {"query": query})
        if not result.success:
            return self._failure(result, started)
        rows = result.output.get("results", [])
        if not rows:
            return RoutedResponse(f"I found no public web results for {query}.", "web_search", perf_counter() - started)
        summary = "; ".join(f"{row['title']} ({row['url']})" for row in rows[:3])
        return RoutedResponse(f"Web results for {query}: {summary}", "web_search", perf_counter() - started)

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
