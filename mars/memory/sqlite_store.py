"""SQLite-backed implementation of the MARS MemoryStore."""

from datetime import datetime, timezone
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from typing import Any

from mars.memory.models import Importance, MemoryCategory, MemoryRecord
from mars.memory.store import MemoryNotFoundError, MemoryStore


_SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id TEXT PRIMARY KEY,
    content TEXT NOT NULL,
    category TEXT NOT NULL,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    importance TEXT NOT NULL,
    metadata TEXT NOT NULL,
    project_id TEXT,
    last_accessed_at TEXT,
    active INTEGER NOT NULL CHECK (active IN (0, 1)),
    archived_at TEXT
);
CREATE TABLE IF NOT EXISTS memory_tags (
    memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
    tag TEXT NOT NULL,
    PRIMARY KEY (memory_id, tag)
);
CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category);
CREATE INDEX IF NOT EXISTS idx_memories_active ON memories(active);
CREATE INDEX IF NOT EXISTS idx_memories_source ON memories(source);
CREATE INDEX IF NOT EXISTS idx_memory_tags_tag ON memory_tags(tag);
"""


def _timestamp(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _parse_timestamp(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class SQLiteMemoryStore(MemoryStore):
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def initialize(self) -> None:
        with self._connection() as connection:
            connection.executescript(_SCHEMA)
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(memories)")}
            if "project_id" not in columns:
                connection.execute("ALTER TABLE memories ADD COLUMN project_id TEXT")
            if "last_accessed_at" not in columns:
                connection.execute("ALTER TABLE memories ADD COLUMN last_accessed_at TEXT")
            connection.execute("CREATE INDEX IF NOT EXISTS idx_memories_project_id ON memories(project_id)")

    def save(self, memory: MemoryRecord) -> MemoryRecord:
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO memories
                (id, content, category, source, created_at, updated_at,
                 importance, metadata, project_id, last_accessed_at, active, archived_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    memory.id,
                    memory.content,
                    memory.category.value,
                    memory.source,
                    _timestamp(memory.created_at),
                    _timestamp(memory.updated_at),
                    memory.importance.value,
                    json.dumps(memory.metadata),
                    memory.project_id,
                    _timestamp(memory.last_accessed_at),
                    int(memory.active),
                    _timestamp(memory.archived_at),
                ),
            )
            connection.executemany(
                "INSERT INTO memory_tags (memory_id, tag) VALUES (?, ?)",
                [(memory.id, tag) for tag in memory.tags],
            )
        return memory

    def get(self, memory_id: str) -> MemoryRecord | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM memories WHERE id = ?", (memory_id,)
            ).fetchone()
            if row is None:
                return None
            accessed = datetime.now(timezone.utc)
            connection.execute("UPDATE memories SET last_accessed_at = ? WHERE id = ?", (_timestamp(accessed), memory_id))
            row = connection.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
            return self._record_from_row(connection, row)

    def list(
        self,
        *,
        category: MemoryCategory | None = None,
        active: bool | None = None,
    ) -> list[MemoryRecord]:
        return self.search(category=category, active=active)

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
        clauses = ["1 = 1"]
        parameters: list[Any] = []
        if text:
            clauses.append("(m.content LIKE ? OR m.source LIKE ?)")
            pattern = f"%{text}%"
            parameters.extend((pattern, pattern))
        if category is not None:
            clauses.append("m.category = ?")
            parameters.append(MemoryCategory(category).value)
        if source is not None:
            clauses.append("m.source = ?")
            parameters.append(source)
        if active is not None:
            clauses.append("m.active = ?")
            parameters.append(int(active))
        if importance is not None:
            clauses.append("m.importance = ?")
            parameters.append(Importance(importance).value)
        if project_id is not None:
            clauses.append("m.project_id = ?")
            parameters.append(project_id)
        for tag in tags:
            clauses.append(
                "EXISTS (SELECT 1 FROM memory_tags mt "
                "WHERE mt.memory_id = m.id AND mt.tag = ?)"
            )
            parameters.append(tag.strip().lower())

        # Ranking is entirely local and deterministic: query relevance, then
        # importance, project match/filter, recency, and finally stable ID.
        relevance = "0"
        relevance_parameters: list[Any] = []
        if text:
            relevance = "CASE WHEN lower(m.content) LIKE lower(?) THEN 1 ELSE 0 END"
            relevance_parameters.append(f"%{text}%")
        query = "SELECT m.*, " + relevance + " AS relevance FROM memories m WHERE " + " AND ".join(clauses) + (
            " ORDER BY relevance DESC, CASE m.importance WHEN 'high' THEN 2 WHEN 'normal' THEN 1 ELSE 0 END DESC, "
            "m.updated_at DESC, m.id ASC"
        )
        with self._connection() as connection:
            rows = connection.execute(query, relevance_parameters + parameters).fetchall()
            return [self._record_from_row(connection, row) for row in rows]

    def update(self, memory: MemoryRecord) -> MemoryRecord:
        with self._connection() as connection:
            existing = connection.execute(
                "SELECT 1 FROM memories WHERE id = ?", (memory.id,)
            ).fetchone()
            if existing is None:
                raise MemoryNotFoundError(memory.id)
            connection.execute(
                """UPDATE memories SET content = ?, category = ?, source = ?,
                created_at = ?, updated_at = ?, importance = ?, metadata = ?, project_id = ?, last_accessed_at = ?,
                active = ?, archived_at = ? WHERE id = ?""",
                (
                    memory.content,
                    memory.category.value,
                    memory.source,
                    _timestamp(memory.created_at),
                    _timestamp(memory.updated_at),
                    memory.importance.value,
                    json.dumps(memory.metadata),
                    memory.project_id,
                    _timestamp(memory.last_accessed_at),
                    int(memory.active),
                    _timestamp(memory.archived_at),
                    memory.id,
                ),
            )
            connection.execute("DELETE FROM memory_tags WHERE memory_id = ?", (memory.id,))
            connection.executemany(
                "INSERT INTO memory_tags (memory_id, tag) VALUES (?, ?)",
                [(memory.id, tag) for tag in memory.tags],
            )
        return memory

    def archive(self, memory_id: str) -> MemoryRecord:
        memory = self.get(memory_id)
        if memory is None:
            raise MemoryNotFoundError(memory_id)
        now = datetime.now(timezone.utc)
        return self.update(
            MemoryRecord(
                content=memory.content,
                category=memory.category,
                source=memory.source,
                importance=memory.importance,
                tags=memory.tags,
                metadata=memory.metadata,
                project_id=memory.project_id,
                id=memory.id,
                created_at=memory.created_at,
                updated_at=now,
                last_accessed_at=memory.last_accessed_at,
                active=False,
                archived_at=now,
            )
        )

    def restore(self, memory_id: str) -> MemoryRecord:
        memory = self.get(memory_id)
        if memory is None:
            raise MemoryNotFoundError(memory_id)
        return self.update(MemoryRecord(
            content=memory.content, category=memory.category, source=memory.source,
            importance=memory.importance, tags=memory.tags, metadata=memory.metadata,
            project_id=memory.project_id, id=memory.id, created_at=memory.created_at,
            updated_at=datetime.now(timezone.utc), last_accessed_at=memory.last_accessed_at,
            active=True, archived_at=None,
        ))

    def count(self, *, active: bool | None = None) -> int:
        query = "SELECT COUNT(*) AS count FROM memories"
        parameters: tuple[Any, ...] = ()
        if active is not None:
            query += " WHERE active = ?"
            parameters = (int(active),)
        with self._connection() as connection:
            return int(connection.execute(query, parameters).fetchone()["count"])

    def delete(self, memory_id: str) -> bool:
        with self._connection() as connection:
            cursor = connection.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            return cursor.rowcount > 0

    def _record_from_row(
        self, connection: sqlite3.Connection, row: sqlite3.Row
    ) -> MemoryRecord:
        tag_rows = connection.execute(
            "SELECT tag FROM memory_tags WHERE memory_id = ? ORDER BY tag", (row["id"],)
        ).fetchall()
        return MemoryRecord(
            content=row["content"],
            category=MemoryCategory(row["category"]),
            source=row["source"],
            importance=Importance(row["importance"]),
            tags=tuple(tag["tag"] for tag in tag_rows),
            metadata=json.loads(row["metadata"]),
            project_id=row["project_id"],
            id=row["id"],
            created_at=_parse_timestamp(row["created_at"]),
            updated_at=_parse_timestamp(row["updated_at"]),
            last_accessed_at=_parse_timestamp(row["last_accessed_at"]),
            active=bool(row["active"]),
            archived_at=_parse_timestamp(row["archived_at"]),
        )
