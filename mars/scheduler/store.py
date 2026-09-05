import json
from pathlib import Path
import sqlite3

class SQLiteSchedulerStore:
    def __init__(self, database_path: str | Path) -> None:
        self.path = Path(database_path); self.path.parent.mkdir(parents=True, exist_ok=True)
        db=sqlite3.connect(self.path)
        try:
            with db: db.execute("CREATE TABLE IF NOT EXISTS schedules (job_id TEXT PRIMARY KEY, payload TEXT NOT NULL, due_at TEXT NOT NULL)")
        finally: db.close()
    def save(self, job: dict) -> None:
        db=sqlite3.connect(self.path)
        try:
            with db: db.execute("INSERT INTO schedules VALUES (?, ?, ?) ON CONFLICT(job_id) DO UPDATE SET payload=excluded.payload,due_at=excluded.due_at", (job["job_id"], json.dumps(job, separators=(",", ":")), job["due_at"]))
        finally: db.close()
    def get(self, job_id: str) -> dict | None:
        db=sqlite3.connect(self.path)
        try: row=db.execute("SELECT payload FROM schedules WHERE job_id=?", (job_id,)).fetchone()
        finally: db.close()
        return json.loads(row[0]) if row else None
    def list(self) -> list[dict]:
        db=sqlite3.connect(self.path)
        try: rows=db.execute("SELECT payload FROM schedules ORDER BY due_at").fetchall()
        finally: db.close()
        return [json.loads(row[0]) for row in rows]
