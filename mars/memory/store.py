"""Provider-independent memory storage contract."""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

from mars.memory.models import Importance, MemoryCategory, MemoryRecord


class MemoryNotFoundError(KeyError):
    """Raised when an operation requires a missing memory record."""


class MemoryStore(ABC):
    @abstractmethod
    def save(self, memory: MemoryRecord) -> MemoryRecord:
        """Persist a new memory record."""

    @abstractmethod
    def get(self, memory_id: str) -> MemoryRecord | None:
        """Return a memory by ID, or None when it does not exist."""

    @abstractmethod
    def list(
        self,
        *,
        category: MemoryCategory | None = None,
        active: bool | None = None,
    ) -> list[MemoryRecord]:
        """List memories using structured filters."""

    @abstractmethod
    def search(
        self,
        text: str | None = None,
        *,
        category: MemoryCategory | None = None,
        tags: tuple[str, ...] = (),
        source: str | None = None,
        active: bool | None = True,
        importance: Importance | None = None,
        project_id: str | None = None,
    ) -> list[MemoryRecord]:
        """Search memories using structured local fields."""

    @abstractmethod
    def update(self, memory: MemoryRecord) -> MemoryRecord:
        """Replace an existing memory record."""

    @abstractmethod
    def archive(self, memory_id: str) -> MemoryRecord:
        """Mark a memory inactive without deleting it."""

    @abstractmethod
    def restore(self, memory_id: str) -> MemoryRecord:
        """Restore an explicitly archived memory."""

    @abstractmethod
    def count(self, *, active: bool | None = None) -> int:
        """Return a bounded aggregate count without exposing record content."""

    @abstractmethod
    def delete(self, memory_id: str) -> bool:
        """Permanently delete a memory when explicitly requested."""

    def update_fields(self, memory_id: str, **changes: Any) -> MemoryRecord:
        """Update selected fields while preserving the record identity."""
        current = self.get(memory_id)
        if current is None:
            raise MemoryNotFoundError(memory_id)
        allowed = {
            "content",
            "category",
            "source",
            "importance",
            "tags",
            "metadata",
            "project_id",
            "last_accessed_at",
            "active",
            "archived_at",
        }
        unknown = set(changes) - allowed
        if unknown:
            raise ValueError(f"Unknown memory fields: {', '.join(sorted(unknown))}")
        from dataclasses import replace

        return self.update(replace(current, updated_at=datetime.now(timezone.utc), **changes))
