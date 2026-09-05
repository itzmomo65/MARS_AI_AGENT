import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from mars.core.agent import MARSAgent
from mars.filesystem import FilesystemLimits, FilesystemService
from mars.llm.mock import MockLLMProvider
from mars.tools.base import PermissionLevel, ToolStatus
from mars.tools.builtin import create_default_registry


class FilesystemStageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name) / "allowed"
        self.outside = Path(self.temp_dir.name) / "outside"
        self.outside.mkdir()
        self.service = FilesystemService((self.root,), FilesystemLimits(32, 32, 2))
        self.agent = MARSAgent(MockLLMProvider(), create_default_registry(self.service))

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_allowed_relative_nested_and_absolute_paths(self) -> None:
        (self.root / "nested").mkdir()
        (self.root / "nested" / "note.txt").write_text("hello", encoding="utf-8")
        self.assertEqual(self.service.read_file("nested/note.txt"), "hello")
        self.assertEqual(self.service.read_file(str(self.root / "nested" / "note.txt")), "hello")
        self.assertEqual(self.service.file_info("nested/note.txt")["type"], "file")

    def test_traversal_absolute_and_symlink_escape_are_denied(self) -> None:
        with self.assertRaises(PermissionError):
            self.service.resolve_allowed("../outside")
        with self.assertRaises(PermissionError):
            self.service.resolve_allowed(str(self.outside))
        target = self.outside / "secret.txt"
        target.write_text("outside", encoding="utf-8")
        link = self.root / "link.txt"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation is unavailable")
        with self.assertRaises(PermissionError):
            self.service.read_file("link.txt")

    def test_file_and_directory_limits(self) -> None:
        (self.root / "large.txt").write_text("x" * 33, encoding="utf-8")
        with self.assertRaises(ValueError):
            self.service.read_file("large.txt")
        (self.root / "one.txt").write_text("1", encoding="utf-8")
        (self.root / "two.txt").write_text("2", encoding="utf-8")
        (self.root / "three.txt").write_text("3", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.service.list_directory(".")
        with self.assertRaises(ValueError):
            self.service.write_file("write.txt", "x" * 33)

    def test_service_lifecycle_and_non_recursive_delete(self) -> None:
        self.service.create_directory("work")
        self.service.create_file("work/a.txt", "alpha")
        self.service.copy_file("work/a.txt", "work/b.txt")
        self.service.rename_file("work/b.txt", "renamed.txt")
        self.service.move_file("work/renamed.txt", "moved.txt")
        self.assertEqual(self.service.read_file("moved.txt"), "alpha")
        self.assertTrue(self.service.delete_file("moved.txt"))
        with self.assertRaises(OSError):
            self.service.delete_directory("work")
        self.service.delete_file("work/a.txt")
        self.assertTrue(self.service.delete_directory("work"))

    def test_confirmation_and_permission_boundaries(self) -> None:
        safe = self.agent.execute_tool("list_directory", {"path": "."})
        self.assertEqual(safe.status, ToolStatus.SUCCESS)
        modifying = self.agent.execute_tool("create_file", {"path": "note.txt", "content": "hello"})
        self.assertEqual(modifying.status, ToolStatus.CONFIRMATION_REQUIRED)
        self.assertEqual(modifying.metadata["operation"], "create_file")
        approved = self.agent.execute_tool(
            "create_file", {"path": "note.txt", "content": "hello"}, confirmation_approved=True
        )
        self.assertEqual(approved.status, ToolStatus.SUCCESS)
        overwrite = self.agent.execute_tool(
            "write_file", {"path": "note.txt", "content": "changed", "overwrite": True}
        )
        self.assertEqual(overwrite.status, ToolStatus.CONFIRMATION_REQUIRED)

    def test_cli_filesystem_read_and_confirmed_create(self) -> None:
        root = Path(__file__).parents[1]
        environment = dict(os.environ)
        environment["MARS_ALLOWED_ROOTS"] = str(self.root)
        environment["MARS_LLM_PROVIDER"] = "mock"
        created = subprocess.run(
            [sys.executable, "-m", "mars", "fs", "create-file", "cli.txt", "--content", "cli"],
            cwd=root,
            env=environment,
            input="y\n",
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(created.returncode, 0, created.stderr)
        self.assertTrue((self.root / "cli.txt").exists())
        read = subprocess.run(
            [sys.executable, "-m", "mars", "fs", "read", "cli.txt"],
            cwd=root,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertIn('"data": "cli"', read.stdout)


if __name__ == "__main__":
    unittest.main()
