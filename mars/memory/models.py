"""Structured memory records and controlled categories."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
import re
from typing import Any
from uuid import uuid4


class MemoryCategory(StrEnum):
    SHORT_TERM = "short_term"
    LONG_TERM = "long_term"
    PROJECT = "project"
    DEVELOPMENT = "development"
    SYSTEM = "system"


class Importance(StrEnum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"


class SensitiveMemoryError(ValueError):
    """Raised when content resembles a credential or secret."""


_SENSITIVE_PATTERNS = (
    re.compile(r"\bpassword\b\s*[:=]", re.IGNORECASE),
    re.compile(r"\b(?:api[_ -]?key|access[_ -]?token|auth[_ -]?token)\b\s*[:=]", re.IGNORECASE),
    re.compile(r"\bsecret\b\s*[:=]", re.IGNORECASE),
    re.compile(r"\bprivate\s+key\b", re.IGNORECASE),
    re.compile(r"\bcredential(?:s)?\b\s*[:=]", re.IGNORECASE),
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class MemoryRecord:
    content: str
    category: MemoryCategory
    source: str = "user"
    importance: Importance = Importance.NORMAL
    tags: tuple[str, ...] = field(default_factory=tuple)
    metadata: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: str(uuid4()))
    created_at: datetime = field(default_factory=_utc_now)
    updated_at: datetime = field(default_factory=_utc_now)
    active: bool = True
    archived_at: datetime | None = None
    project_id: str | None = None
    last_accessed_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.content, str) or not self.content.strip():
            raise ValueError("Memory content cannot be empty")
        if not isinstance(self.category, MemoryCategory):
            object.__setattr__(self, "category", MemoryCategory(self.category))
        if not isinstance(self.importance, Importance):
            object.__setattr__(self, "importance", Importance(self.importance))
        if not self.source.strip():
            raise ValueError("Memory source cannot be empty")
        if self.project_id is not None and not self.project_id.strip():
            raise ValueError("Project identifier cannot be empty")
        if any(pattern.search(self.content) for pattern in _SENSITIVE_PATTERNS):
            raise SensitiveMemoryError("Memory content resembles sensitive credential data")
        normalized_tags = tuple(
            dict.fromkeys(tag.strip().lower() for tag in self.tags if tag.strip())
        )
        object.__setattr__(self, "tags", normalized_tags)
        if not self.active and self.archived_at is None:
            object.__setattr__(self, "archived_at", self.updated_at)

    @classmethod
    def create(
        cls,
        content: str,
        category: MemoryCategory,
        source: str = "user",
        importance: Importance = Importance.NORMAL,
        tags: tuple[str, ...] | list[str] = (),
        metadata: dict[str, Any] | None = None,
        project_id: str | None = None,
    ) -> "MemoryRecord":
        return cls(
            content=content,
            category=category,
            source=source,
            importance=importance,
            tags=tuple(tags),
            metadata=metadata or {},
            project_id=project_id,
        )
