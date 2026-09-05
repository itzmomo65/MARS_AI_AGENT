import json
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mars.core.agent import MARSAgent
from mars.llm.mock import MockLLMProvider
from mars.memory import Importance, MemoryCategory, MemoryNotFoundError, MemoryRecord, SQLiteMemoryStore
from mars.memory.errors import SensitiveMemoryError


class MemorySystemTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "memory.db"
        self.store = SQLiteMemoryStore(self.database_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_record_creation_category_importance_and_sensitive_guard(self) -> None:
        memory = MemoryRecord.create(
            "The MARS project uses Python.",
            MemoryCategory.PROJECT,
            importance=Importance.HIGH,
            tags=["Project", "python", "python"],
        )
        self.assertEqual(memory.category, MemoryCategory.PROJECT)
        self.assertEqual(memory.importance, Importance.HIGH)
        self.assertEqual(memory.tags, ("project", "python"))
        self.assertIsInstance(memory.created_at, datetime)
        with self.assertRaises(ValueError):
            MemoryRecord.create("", MemoryCategory.LONG_TERM)
        with self.assertRaises(SensitiveMemoryError):
            MemoryRecord.create("password: do-not-store", MemoryCategory.LONG_TERM)

    def test_database_initialization_and_create_retrieve(self) -> None:
        memory = MemoryRecord.create(
            "MARS is my personal AI project.",
            MemoryCategory.LONG_TERM,
            source="user",
            metadata={"origin": "test"},
        )
        self.assertEqual(self.store.save(memory), memory)
        retrieved = self.store.get(memory.id)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved.content, memory.content)
        self.assertEqual(retrieved.metadata, {"origin": "test"})
        self.assertEqual(self.store.get("missing"), None)

    def test_list_search_category_tags_source_and_active_filters(self) -> None:
        first = self.store.save(
            MemoryRecord.create(
                "MARS uses SQLite memory.",
                MemoryCategory.PROJECT,
                source="notes",
                tags=["mars", "database"],
            )
        )
        second = self.store.save(
            MemoryRecord.create(
                "A development task is pending.",
                MemoryCategory.DEVELOPMENT,
                source="build",
                tags=["code"],
            )
        )
        self.store.archive(second.id)
        self.assertEqual(len(self.store.list(category=MemoryCategory.PROJECT)), 1)
        self.assertEqual(self.store.search("SQLite")[0].id, first.id)
        self.assertEqual(self.store.search(tags=("database",))[0].id, first.id)
        self.assertEqual(self.store.search(source="build", active=None)[0].id, second.id)
        self.assertEqual(len(self.store.search(active=False)), 1)
        self.assertEqual(len(self.store.search(category=MemoryCategory.SYSTEM)), 0)

    def test_update_archive_and_delete_lifecycle(self) -> None:
        memory = self.store.save(MemoryRecord.create("Initial", MemoryCategory.SHORT_TERM))
        updated = replace(
            memory,
            content="Updated",
            tags=("changed",),
            updated_at=datetime.now(timezone.utc),
        )
        self.assertEqual(self.store.update(updated).content, "Updated")
        archived = self.store.archive(memory.id)
        self.assertFalse(archived.active)
        self.assertIsNotNone(archived.archived_at)
        self.assertTrue(self.store.delete(memory.id))
        self.assertFalse(self.store.delete(memory.id))
        with self.assertRaises(MemoryNotFoundError):
            self.store.archive(memory.id)

    def test_sqlite_persists_across_store_instances(self) -> None:
        memory = self.store.save(MemoryRecord.create("Persistent", MemoryCategory.SYSTEM))
        reopened = SQLiteMemoryStore(self.database_path)
        self.assertEqual(reopened.get(memory.id).content, "Persistent")

    def test_agent_memory_integration(self) -> None:
        agent = MARSAgent(MockLLMProvider(), memory_store=self.store)
        memory = agent.remember(
            "My project is called MARS.",
            MemoryCategory.LONG_TERM,
            tags=("project",),
        )
        results = agent.recall("MARS")
        self.assertEqual(results[0].id, memory.id)
        self.assertEqual(agent.get_memory(memory.id).id, memory.id)
        agent.archive_memory(memory.id)
        self.assertEqual(agent.recall("MARS"), [])
        self.assertFalse(agent.delete_memory("missing"))

    def test_cli_memory_operations(self) -> None:
        root = Path(__file__).parents[1]
        with tempfile.TemporaryDirectory() as data_dir:
            environment = {"MARS_DATA_DIR": data_dir}

            def run(*args: str) -> subprocess.CompletedProcess[str]:
                merged_environment = dict(**environment)
                import os

                merged_environment.update(os.environ)
                return subprocess.run(
                    [sys.executable, "-m", "mars", *args],
                    cwd=root,
                    env=merged_environment,
                    capture_output=True,
                    text=True,
                    check=False,
                )

            saved = run(
                "memory",
                "save",
                "--category",
                "long_term",
                "--content",
                "Example memory",
                "--tag",
                "example",
            )
            self.assertEqual(saved.returncode, 0, saved.stderr)
            saved_record = json.loads(saved.stdout)
            memory_id = saved_record["id"]

            searched = run("memory", "search", "Example")
            self.assertEqual(searched.returncode, 0, searched.stderr)
            self.assertEqual(json.loads(searched.stdout)[0]["id"], memory_id)

            archived = run("memory", "archive", memory_id)
            self.assertEqual(archived.returncode, 0, archived.stderr)
            self.assertFalse(json.loads(archived.stdout)["active"])

            deleted = run("memory", "delete", memory_id)
            self.assertEqual(deleted.returncode, 0, deleted.stderr)
            self.assertTrue(json.loads(deleted.stdout)["deleted"])


if __name__ == "__main__":
    unittest.main()
