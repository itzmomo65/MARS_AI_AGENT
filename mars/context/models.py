"""Context items with explicit provenance and trust metadata."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class ContextSource(StrEnum):
    CONVERSATION = "conversation"
    MEMORY = "memory"
    TOOL_RESULT = "tool_result"
    VISION = "vision"
    BROWSER = "browser"


@dataclass(frozen=True)
class ContextItem:
    source: ContextSource
    content: str
    relevance: float = 0.0
    trusted: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source.value,
            "content": self.content,
            "relevance": self.relevance,
            "trusted": self.trusted,
            "metadata": self.metadata,
        }
