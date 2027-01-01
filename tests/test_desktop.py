from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from mars.config import Settings
from mars.desktop.application import create_application
from mars.workspace import desktop


class DesktopTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = create_application(Settings(data_dir=self.root / "data"))
        self.space = self.app.workspace
        self.old = self.space.store.create("Old calculator")
        self.space.store.write(self.old, {"index.html": "<p>hi</p>"})
        self.original = self.space.store.folder(self.old)
        self.space.use_home(self.root / "home")
        self.desk = self.space.desktop

    def test_old_projects_are_copied_and_kept(self):
        self.assertTrue((self.root / "home" / "Projects" / self.old / "index.html").is_file())
        self.assertTrue((self.original / "index.html").is_file())
        self.assertEqual(self.desk.projects()[0]["name"], "Old calculator")

    def test_files_go_to_the_recycle_bin_and_come_back(self):
        path = self.desk.new("Files", "notes.txt", False)
        self.desk.write(path, "hello")
        box = self.desk.delete(path)
        self.assertFalse((self.desk.home / path).exists())
        self.assertEqual(self.desk.restore(box), "Files/notes.txt")
        self.assertEqual(self.desk.read("Files/notes.txt"), "hello")
        self.assertIn("Restored", self.desk.history()[0]["what"])

    def test_nothing_outside_the_folder_can_be_touched(self):
        for bad in ("..", "Files/../../data", "Projects", "C:/Windows", f"Projects/{self.old}/.mars/project.json"):
            with self.assertRaises(ValueError, msg=bad):
                self.desk.delete(bad)
        with self.assertRaises(ValueError):
            self.desk.new("Files", "..\\x", False)

    def test_code_is_never_run_by_open(self):
        path = self.desk.new("Files", "run.py", False)
        with patch.object(desktop.windows, "open_document") as opened:
            self.desk.open_in_windows(path)
        self.assertEqual(opened.call_args.args[0], (self.desk.home / "Files").resolve())

    def test_mars_knows_the_projects(self):
        self.assertIn("Old calculator", self.app.chat("what are my projects", speak=False)["message"])
        self.desk.remember("Saved something")
        self.assertIn("Saved something", self.app.chat("what did I work on", speak=False)["message"])
        with patch.object(desktop.windows, "open_document") as opened:
            self.app.chat("open my calculator project", speak=False)
        opened.assert_called_once()

    def test_open_friday_shows_the_desktop(self):
        shown = []
        self.space.url, self.space.window = "http://127.0.0.1:1/", shown.append
        self.assertIn("Opening your desktop", self.app.chat("open FRIDAY", speak=False)["message"])
        self.assertEqual(shown, ["http://127.0.0.1:1/desktop"])
        closed = []
        self.space.window_close = lambda: closed.append(True)
        self.app.chat("back to windows", speak=False)
        self.assertEqual(closed, [True])


if __name__ == "__main__":
    unittest.main()
