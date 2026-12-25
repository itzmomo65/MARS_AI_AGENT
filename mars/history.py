"""Conversation history shown on the desktop screen, saved on this PC only."""

from datetime import datetime
import json
from pathlib import Path
from threading import Lock


class ChatHistory:
    def __init__(self, path: Path, limit: int = 200) -> None:
        self.path = path
        self.limit = limit
        self._lock = Lock()
        self._items: list[dict[str, str]] = []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            lines = []
        for line in lines[-limit:]:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict) and {"role", "text"} <= item.keys():
                self._items.append(item)

    def add(self, role: str, text: str, source: str) -> None:
        item = {"role": role, "text": text, "source": source, "time": datetime.now().isoformat(timespec="seconds")}
        with self._lock:
            self._items = (self._items + [item])[-self.limit :]
            self._save()

    def items(self) -> list[dict[str, str]]:
        with self._lock:
            return list(self._items)

    def clear(self) -> None:
        with self._lock:
            self._items = []
            self._save()

    def _save(self) -> None:
        # A full disk or a locked file must not break the chat itself.
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in self._items), encoding="utf-8")
        except OSError:
            pass
