"""Notification boundary that deliberately contains no credentials or OS control."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Protocol
from uuid import uuid4


class NotificationPriority(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class Notification:
    title: str
    message: str
    priority: NotificationPriority = NotificationPriority.INFO
    category: str = "general"
    related_id: str | None = None
    notification_id: str = field(default_factory=lambda: str(uuid4()))
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def as_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["priority"] = self.priority.value
        data["timestamp"] = self.timestamp.isoformat()
        return data


class NotificationProvider(Protocol):
    def send(self, notification: Notification) -> None: ...


class InMemoryNotificationProvider:
    """Deterministic test and CLI provider; it never talks to the OS."""
    def __init__(self) -> None:
        self.notifications: list[Notification] = []

    def send(self, notification: Notification) -> None:
        self.notifications.append(notification)


class NotificationManager:
    """Sanitizes, bounds, and retains a small local notification history."""
    def __init__(self, provider: NotificationProvider | None = None, *, history_limit: int = 100) -> None:
        self.provider = provider or InMemoryNotificationProvider()
        self.history_limit = max(1, min(history_limit, 500))
        self._history: list[Notification] = []

    def notify(self, title: str, message: str, *, priority: NotificationPriority = NotificationPriority.INFO,
               category: str = "general", related_id: str | None = None) -> Notification:
        # Status text may originate in a tool/provider. Keep it small and avoid
        # accidentally turning a notification into a secret transport channel.
        notification = Notification(self._clean(title, 120), self._clean(message, 1000), priority, self._clean(category, 64), related_id)
        self.provider.send(notification)
        self._history.append(notification)
        del self._history[:-self.history_limit]
        return notification

    def list(self) -> list[dict[str, object]]:
        return [item.as_dict() for item in reversed(self._history)]

    @staticmethod
    def _clean(value: str, limit: int) -> str:
        value = " ".join(str(value).replace("\x00", "").split())[:limit]
        for marker in ("api_key", "access_token", "refresh_token", "password", "cookie", "session_token"):
            if marker in value.lower():
                return "Sensitive details withheld"
        return value or "MARS"
