"""Folders and many files, small edits, safe delete, and running a frontend with a backend."""

import json
from pathlib import Path
import shutil
import tempfile
from time import monotonic, sleep
import unittest

from mars.workspace import project
from mars.workspace.checks import check, parse_ops, patch
from mars.workspace.store import Store, shareable


class OpsTests(unittest.TestCase):
    def test_reads_write_edit_rename_and_delete_in_order(self):
        reply = ("=== FILE: backend/app.py ===\nx = 1\n=== END ===\n=== EDIT: a.py ===\n<<<<<<< SEARCH\nold\n=======\nnew\n"
                 ">>>>>>> REPLACE\n=== END ===\n=== RENAME: b.py -> lib/b.py ===\n=== DELETE: c.py ===\n")
        self.assertEqual([op[:2] for op in parse_ops(reply)],
                         [("write", "backend/app.py"), ("edit", "a.py"), ("rename", "b.py"), ("delete", "c.py")])
        self.assertEqual(parse_ops(reply)[1][2], [("old\n", "new\n")])

    def test_edit_changes_only_named_lines_and_refuses_a_guess(self):
        code = "def a():\n    return 1\n\ndef b():\n    return 1\n"
        self.assertEqual(patch(code, [("def b():\n    return 1\n", "def b():\n    return 2\n")]),
                         "def a():\n    return 1\n\ndef b():\n    return 2\n")
        self.assertIsNone(patch(code, [("    return 1\n", "    return 3\n")]))  # Two places match.
        self.assertIsNone(patch(code, [("missing\n", "x\n")]))

    def test_framework_files_are_not_called_broken(self):
        files = {"package.json": "{}", "index.html": '<script type="module" src="/src/main.jsx"></script>',
                 "src/App.js": "export default function App() { return <div>Hi</div>; }\n"}
        self.assertEqual(check(files), [])

    def test_private_file_is_not_shared(self):
        files = {".env": "PASSWORD=x", "api/.env.local": "y", ".env.example": "PASSWORD=", "package-lock.json": "{}", "a.js": "1"}
        self.assertEqual(sorted(shareable(files)), [".env.example", "a.js"])


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name))
        self.ident = self.store.create("shop")

    def test_rename_never_overwrites_and_undo_brings_folders_back(self):
        self.store.write(self.ident, {"a.py": "a", "b.py": "b"})
        with self.assertRaises(ValueError):
            self.store.rename(self.ident, "a.py", "b.py")
        with self.assertRaises(ValueError):
            self.store.rename(self.ident, "a.py", "../a.py")
        self.store.snapshot(self.ident)
        self.store.rename(self.ident, "a.py", "lib/a.py")
        self.assertIn("lib/a.py", self.store.files(self.ident))
        self.store.undo(self.ident)
        self.assertEqual(sorted(self.store.files(self.ident)), ["a.py", "b.py"])
        self.assertFalse((self.store.folder(self.ident) / "lib").exists())

    def test_installed_packages_are_not_read(self):
        folder = self.store.folder(self.ident)
        for name in ("node_modules/x/index.js", ".venv/lib/y.py"):
            (folder / name).parent.mkdir(parents=True)
            (folder / name).write_text("x")
        self.assertEqual(self.store.files(self.ident), {})


class ProjectTests(unittest.TestCase):
    def test_finds_backend_first_then_frontend(self):
        files = {"backend/main.py": "from fastapi import FastAPI\napp = FastAPI()\n", "backend/requirements.txt": "fastapi\nuvicorn\n",
                 "frontend/package.json": json.dumps({"scripts": {"dev": "vite"}, "devDependencies": {"vite": "1"}}),
                 "frontend/index.html": "<div></div>", "frontend/src/main.jsx": "x"}
        back, front = project.detect(files)
        self.assertEqual((back.folder, back.kind, back.start[1:3]), ("backend", "python", ["-m", "uvicorn"]))
        self.assertEqual((front.folder, front.start), ("frontend", ["npm", "run", "dev"]))
        self.assertIn("vite", " ".join(project.plan([back, front])))

    def test_one_script_and_one_page_stay_simple(self):
        self.assertTrue(project.is_simple({"main.py": "print(1)"}, project.detect({"main.py": "print(1)"})))
        self.assertEqual([p.kind for p in project.detect({"index.html": "x", "style.css": "y"})], ["static"])
        files = {"app.py": "from flask import Flask", "templates/index.html": "x"}
        self.assertEqual([p.kind for p in project.detect(files)], ["python"])

    def test_missing_tool_offers_an_install_command(self):
        original, shutil.which = shutil.which, lambda _name, *a, **k: None
        try:
            needed = project.missing(project.detect({"go.mod": "module x", "main.go": "package main"}))
        finally:
            shutil.which = original
        self.assertEqual(needed, [{"name": "Go", "command": "winget install --id GoLang.Go -e"}])

    def test_keys_are_not_passed_to_the_program(self):
        import os
        os.environ["MARS_TEST_API_KEY"] = "x"
        self.addCleanup(os.environ.pop, "MARS_TEST_API_KEY")
        self.assertNotIn("MARS_TEST_API_KEY", project.environment())

    def test_starts_finds_the_address_and_stops(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            code = "import time\nprint('on http://127.0.0.1:8977/', flush=True)\ntime.sleep(60)\n"
            (folder / "server.py").write_text(code)
            runner = project.AppRunner()
            runner.start(folder, project.detect({"server.py": code}))
            end = monotonic() + 10
            while not runner.url and monotonic() < end:
                sleep(.05)
            self.assertEqual(runner.url, "http://127.0.0.1:8977/")
            runner.stop()
            sleep(.2)
            self.assertFalse(runner.running())

    def test_a_crash_is_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "server.py").write_text("raise SystemExit(3)\n")
            problems = project.AppRunner().test(folder, project.detect({"server.py": "x"}), wait=5)
            self.assertIn("crashed", problems[0])


if __name__ == "__main__":
    unittest.main()


class WorkspaceFolderTests(unittest.TestCase):
    """The agents and the page, working on a project with folders."""

    def setUp(self):
        from unittest.mock import patch as mock
        from mars.workspace import Workspace
        from tests.test_workspace import App, FakeModels
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        app, self.models = App(Path(temp.name)), FakeModels()
        self.space = Workspace(app, Path(temp.name) / "ws", self.models)
        hidden = mock("mars.workspace.browser.inspect", return_value=([], None, False))
        hidden.start()
        self.addCleanup(hidden.stop)
        self.ident = self.space.store.create("shop")
        self.space.store.write(self.ident, {"backend/app.py": "PORT = 1\nDEBUG = False\n", "backend/old.py": "x\n",
                                            ".env": "PASSWORD=hunter2\n"})
        self.space.current = self.ident

    def files(self):
        return self.space.store.files(self.ident)

    def chat(self, text):
        reply = self.space.api("chat", {"message": text})["reply"]
        for _ in range(500):
            if not self.space.busy:
                return reply
            sleep(.02)
        self.fail("build did not finish")

    def test_small_edit_new_folder_and_delete_only_after_yes(self):
        self.models.coder = ["=== EDIT: backend/app.py ===\n<<<<<<< SEARCH\nPORT = 1\n=======\nPORT = 2\n>>>>>>> REPLACE\n=== END ===\n"
                             "=== FILE: frontend/index.html ===\n<p>hi</p>\n=== END ===\n=== DELETE: backend/old.py ===\n"
                             "=== FILE: .env ===\nPASSWORD=gone\n=== END ===\n"]
        self.chat("add a front page")
        self.assertEqual(self.files()["backend/app.py"], "PORT = 2\nDEBUG = False\n")
        self.assertIn("frontend/index.html", self.files())
        self.assertEqual(self.files()[".env"], "PASSWORD=hunter2\n")
        self.assertIn("backend/old.py", self.files())  # Still there: not agreed yet.
        self.assertEqual(self.space.state()["pending_delete"], ["backend/old.py"])
        self.assertFalse([p for _, p in self.models.asked if "hunter2" in p])
        self.chat("delete them")
        self.assertNotIn("backend/old.py", self.files())
        self.space.api("undo", {})
        self.assertIn("backend/old.py", self.files())

    def test_keep_leaves_the_file(self):
        self.models.coder = ["=== DELETE: backend/old.py ===\n"]
        self.chat("remove the old file")
        self.chat("keep them")
        self.assertIn("backend/old.py", self.files())
        self.assertEqual(self.space.state()["pending_delete"], [])

    def test_a_question_is_answered_without_building(self):
        ask = self.models.ask
        self.models.ask = lambda role, *a, **k: ("It is in backend.", "fake") if role == "chat" else ask(role, *a, **k)
        self.assertEqual(self.chat("where is the port set?"), "It is in backend.")
        self.assertEqual([r for r, _ in self.models.asked if r == "coder"], [])

    def test_rename_and_delete_a_folder_from_the_tree(self):
        self.space.api("rename", {"name": "backend", "to": "server"})
        self.assertEqual(sorted(self.files()), [".env", "server/app.py", "server/old.py"])
        self.space.api("delete", {"name": "server"})
        self.assertEqual(list(self.files()), [".env"])
        with self.assertRaises(ValueError):
            self.space.api("delete", {"name": "../.."})

    def test_run_plan_says_what_will_happen(self):
        self.space.store.write(self.ident, {"backend/requirements.txt": "flask\n"})
        plan = self.space.api("runplan", {})
        self.assertFalse(plan["web"])
        self.assertIn("flask", " ".join(plan["lines"]))


class FakeUser32:
    """Just enough of Windows to see what would be pressed."""

    def __init__(self):
        self.cursor, self.front, self.sent, self.covered, self.hand = [0, 0], 7, [], False, False

    def FindWindowExW(self, parent, after, kind, title):
        return 7 if after is None else 0

    def IsWindowVisible(self, handle):
        return True

    def GetForegroundWindow(self):
        return self.front

    def SetForegroundWindow(self, handle):
        return False

    def ClientToScreen(self, window, point):
        point._obj.x, point._obj.y = 100, 50

    def GetCursorPos(self, point):
        point._obj.x, point._obj.y = self.cursor

    def SetCursorPos(self, x, y):
        self.cursor = [x + (40 if self.hand else 0), y]

    def WindowFromPoint(self, point):
        return 9 if self.covered else 7

    def GetAncestor(self, handle, flag):
        return handle

    def SendInput(self, count, batch, size):
        self.sent += list(batch)
        return count


class RealInputTests(unittest.TestCase):
    def setUp(self):
        from mars.workspace.realinput import RealInput
        self.windows = FakeUser32()
        self.hands = RealInput(self.windows, pause=lambda _s: None)

    def test_clicks_the_right_dot_with_windows_scaling(self):
        self.hands.click(10, 20, 1.5)
        self.assertEqual(self.windows.cursor, [115, 80])
        self.assertEqual(len(self.windows.sent), 2)

    def test_presses_nothing_on_another_window(self):
        self.windows.front = 3
        with self.assertRaises(RuntimeError):
            self.hands.type("secret")
        self.windows.front, self.windows.covered = 7, True
        with self.assertRaises(RuntimeError):
            self.hands.click(1, 1, 1)
        self.assertEqual(self.windows.sent, [])

    def test_your_hand_on_the_mouse_stops_her(self):
        from mars.workspace.realinput import Touched
        self.windows.hand = True
        with self.assertRaises(Touched):
            self.hands.click(300, 300, 1)
        self.assertEqual(self.windows.sent, [])


class LockTests(unittest.TestCase):
    def test_lock_counts_only_in_front_of_the_workspace(self):
        from mars.workspace import Workspace
        from tests.test_workspace import App, FakeModels
        with tempfile.TemporaryDirectory() as temp:
            space = Workspace(App(Path(temp)), Path(temp) / "ws", FakeModels())
            space.locked = "shop"
            space.windows = ["browser", "workspace"]
            self.assertEqual(space.locked_here(), "")
            space.windows = ["workspace"]
            self.assertEqual(space.locked_here(), "shop")


class WatchdogTests(unittest.TestCase):
    def test_a_silent_model_is_given_up_on(self):
        from mars.workspace import models

        lines = [b": still working", b": still working"]
        original = models.monotonic
        times = iter([0, 100, 200])
        models.monotonic = lambda: next(times)
        try:
            with self.assertRaisesRegex(ValueError, "too slow"):
                models.read_stream(lines, watch=True)
        finally:
            models.monotonic = original

    def test_the_next_model_takes_the_job(self):
        from mars.workspace.models import Models
        with tempfile.TemporaryDirectory() as temp:
            brain = Models(Path(temp), "http://127.0.0.1:1/v1", "m")
            brain.key = lambda provider="nvidia": "k"
            asked = []

            def online(provider, name, system, prompt, image):
                asked.append(name)
                if len(asked) == 1:
                    raise ValueError("too slow to start")
                return "ok"

            brain._online = online
            reply, model = brain.ask("coder", "s", "p")
            self.assertEqual((reply, model, len(asked)), ("ok", asked[1], 2))
            self.assertIn("too slow", brain.live.failed[0])
            self.assertEqual(brain.ask("coder", "s", "p")[1], asked[1])  # The slow one rests.
            self.assertNotEqual(brain.ask("coder", "s", "p", skip=asked[1])[1], asked[1])


class DeleteForeverTests(unittest.TestCase):
    def test_only_things_in_the_bin_can_go_forever(self):
        from mars.workspace.desktop import Desktop
        from tests.test_workspace import App
        with tempfile.TemporaryDirectory() as temp:
            desk = Desktop(App(Path(temp)), Path(temp) / "home")
            (desk.home / "Files" / "a.txt").write_text("x")
            with self.assertRaises(ValueError):
                desk.purge("Files/a.txt")
            box = desk.delete("Files/a.txt")
            self.assertEqual(desk.api({"do": "purge", "path": box})["message"], "a.txt")
            self.assertEqual(desk.list("Recycle Bin"), [])
