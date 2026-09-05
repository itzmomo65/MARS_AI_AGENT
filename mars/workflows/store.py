"""Workflow persistence in the existing local task SQLite database."""

import json
from datetime import datetime
from pathlib import Path
import sqlite3

from mars.planning import Plan
from mars.workflows.models import WorkflowDefinition, WorkflowRun, WorkflowStatus


class SQLiteWorkflowStore:
    def __init__(self, database_path: str | Path) -> None:
        self.path = Path(database_path); self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path)
        try:
            with db: db.execute("CREATE TABLE IF NOT EXISTS workflows (workflow_id TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at TEXT NOT NULL)")
        finally: db.close()

    def save(self, run: WorkflowRun) -> None:
        payload = {"id": run.workflow_id, "name": run.definition.name, "description": run.definition.description, "plan": run.definition.plan.as_dict(), "parameters": run.definition.parameters, "status": run.status.value, "task_id": run.task_id, "current_step": run.current_step, "checkpoints": run.checkpoints, "events": run.events[-100:], "error": run.error, "created_at": run.created_at.isoformat(), "updated_at": run.updated_at.isoformat()}
        db = sqlite3.connect(self.path)
        try:
            with db: db.execute("INSERT INTO workflows VALUES (?, ?, ?) ON CONFLICT(workflow_id) DO UPDATE SET payload=excluded.payload, updated_at=excluded.updated_at", (run.workflow_id, json.dumps(payload, separators=(",", ":")), run.updated_at.isoformat()))
        finally: db.close()

    def get(self, workflow_id: str) -> WorkflowRun | None:
        db = sqlite3.connect(self.path)
        try: row = db.execute("SELECT payload FROM workflows WHERE workflow_id=?", (workflow_id,)).fetchone()
        finally: db.close()
        return self._decode(row[0]) if row else None

    def list(self, limit: int = 100) -> list[WorkflowRun]:
        db = sqlite3.connect(self.path)
        try: rows = db.execute("SELECT payload FROM workflows ORDER BY updated_at DESC LIMIT ?", (max(1, min(limit, 100)),)).fetchall()
        finally: db.close()
        return [self._decode(row[0]) for row in rows]

    @staticmethod
    def _decode(payload: str) -> WorkflowRun:
        value = json.loads(payload); definition = WorkflowDefinition(value["name"], value["description"], Plan.from_dict(value["plan"]), value.get("parameters", {}))
        return WorkflowRun(definition, value["id"], WorkflowStatus(value["status"]), value.get("task_id"), int(value["current_step"]), list(value.get("checkpoints", [])), list(value.get("events", [])), value.get("error"), datetime.fromisoformat(value["created_at"]), datetime.fromisoformat(value["updated_at"]))
