"""Local SQLite persistence for bounded task recovery and history."""

from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import sqlite3
from typing import Iterator

from mars.planning import Plan
from mars.tasks.models import Task, TaskStatus, TaskStepResult
from mars.tools.base import ToolResult, ToolStatus


class SQLiteTaskStore:
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute("CREATE TABLE IF NOT EXISTS tasks (task_id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL)")

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def save(self, task: Task) -> Task:
        payload = json.dumps(task.as_dict(), separators=(",", ":"), default=str)
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO tasks(task_id, payload, updated_at) VALUES (?, ?, ?) ON CONFLICT(task_id) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at",
                (task.task_id, payload, task.updated_at.isoformat()),
            )
        return task

    def get(self, task_id: str) -> Task | None:
        with self._connection() as connection:
            row = connection.execute("SELECT payload FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
        return self._decode(row["payload"]) if row else None

    def list(self, *, limit: int = 100) -> list[Task]:
        limit = max(1, min(limit, 100))
        with self._connection() as connection:
            rows = connection.execute("SELECT payload FROM tasks ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._decode(row["payload"]) for row in rows]

    @staticmethod
    def _decode(payload: str) -> Task:
        value = json.loads(payload)
        task = Task(
            description=value["description"], plan=Plan.from_dict(value["plan"]), task_id=value["task_id"],
            status=TaskStatus(value["status"]), current_step=int(value["current_step"]),
            created_at=datetime.fromisoformat(value["created_at"]),
            started_at=datetime.fromisoformat(value["started_at"]) if value.get("started_at") else None,
            completed_at=datetime.fromisoformat(value["completed_at"]) if value.get("completed_at") else None,
            updated_at=datetime.fromisoformat(value["updated_at"]), error=value.get("error"),
            checkpoints=list(value.get("checkpoints", [])), events=list(value.get("events", [])),
            pending_confirmation=value.get("pending_confirmation"),
        )
        task.step_results = [TaskStepResult(
            item["step_id"], ToolResult(
                success=bool(item["success"]), error=item.get("error"), tool_name=item.get("tool_name"),
                status=ToolStatus(item["status"]),
            ), int(item.get("attempts", 1)),
        ) for item in value.get("step_results", [])]
        return task
