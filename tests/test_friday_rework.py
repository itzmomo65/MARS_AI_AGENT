import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from mars.config import Settings
from mars.desktop.application import create_application
from mars.workspace import appicons, desktop, web_address, browser_order


class Models:
    def __init__(self):
        self.replies = []

    def ask(self, role, system, prompt, *, image=None, online=True):
        return (self.replies.pop(0) if self.replies else "Sure, Boss."), "fake"

    def key(self, provider="nvidia"):
        return ""


class ReworkTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = create_application(Settings(data_dir=self.root / "data"))
        self.space = self.app.workspace
        self.space.models = self.models = Models()
        self.space.use_home(self.root / "home")
        self.app.assistant.settings_path = self.root / "settings.json"

    def speakers(self):
        return [m["who"] for m in self.space.group()["messages"]]

    def test_mars_joins_and_leaves_the_group_chat(self):
        self.assertIn("I'm here", self.space.handle("Friday, invite MARS."))
        self.assertTrue(self.space.group()["mars"])
        self.assertIn("All yours", self.space.handle("MARS, you can go."))
        self.assertFalse(self.space.group()["mars"])
        self.assertEqual(self.speakers(), ["you", "note", "mars", "you", "mars", "note"])

    def test_friday_never_controls_the_rest_of_windows(self):
        self.app.assistant.who = "friday"
        for words in ("click", "type hello", "press enter", "move mouse left", "open notepad"):
            self.assertIn("outside my desktop", self.app.assistant.handle(words, "voice") or "", words)
        self.assertFalse(self.app.assistant.pilot.busy)

    def test_friday_browses_inside_her_desktop(self):
        self.space.handle("search for blue whales")
        self.assertEqual(self.space.ui[-1], {"seq": self.space.ui[-1]["seq"], "do": "browse",
                                             "value": "https://www.google.com/search?q=blue+whales"})

    def test_browser_never_opens_files_or_mars(self):
        self.assertEqual(web_address("youtube.com"), "https://youtube.com")
        self.assertTrue(web_address("file:///C:/x").startswith("https://www.google.com/search"))
        with self.assertRaises(ValueError):
            web_address("http://127.0.0.1:8000/api")
        self.assertEqual(browser_order({"order": "hide"}), {"order": "hide"})
        with self.assertRaises(ValueError):
            browser_order({"order": "run"})

    def test_desk_pilot_makes_files_and_asks_before_deleting(self):
        self.models.replies = [json.dumps({"do": "file", "path": "Files", "name": "a.py", "text": "d = {}\n"}),
                               json.dumps({"do": "delete", "path": "Files/a.py"}), '{"do":"done","text":"ok"}']
        self.space.pilot.start("make a file")
        self.space.pilot.thread.join(5)
        self.assertEqual((self.root / "home/Files/a.py").read_text(), "d = {}\n")
        self.assertEqual(self.space.pilot.status, "Waiting for your yes")
        self.app.assistant.who = "friday"
        self.app.assistant.handle("yes", "voice")
        self.space.pilot.thread.join(5)
        self.assertFalse((self.root / "home/Files/a.py").exists())

    def steps(self, goal, *replies):
        self.models.replies = [json.dumps(r) for r in replies]
        self.space.pilot.pause = lambda seconds: None
        said = self.space.pilot.respond(goal)
        if self.space.pilot.thread:
            self.space.pilot.thread.join(5)
        return said

    def test_she_says_what_she_understood_and_can_undo_it(self):
        said = self.steps("mak a fil notes", {"do": "file", "path": "Files", "name": "notes.txt", "say": "Making notes.txt"},
                          {"do": "done", "text": "ok"})
        self.assertEqual(said, "Making notes.txt")
        self.assertTrue((self.root / "home/Files/notes.txt").exists())
        self.steps("undo that", {"do": "undo"})
        self.assertFalse((self.root / "home/Files/notes.txt").exists())

    def web_page(self, *names):
        sent = []

        def answer(order):
            if order["order"] != "run":
                return
            value = {"ok": True} if '"look"' not in order["script"].rsplit("(", 1)[-1] else {
                "title": "Shop", "url": "https://shop.test", "text": "A shop",
                "items": [{"n": i + 1, "kind": "button", "name": n} for i, n in enumerate(names)]}
            self.space.web_answer(f"{order['id']} {json.dumps(value)}")
        self.space.native_browser = answer
        return sent

    def test_she_reads_a_page_and_asks_before_a_risky_click(self):
        self.web_page("More", "Buy now")
        self.steps("look at the page and press buy", {"do": "look", "say": "Looking"}, {"do": "click", "n": 2})
        self.assertEqual(self.space.pilot.status, "Waiting for your yes")
        self.assertIn("Buy now", self.space.group()["messages"][-1]["text"])

    def test_reminders_can_be_removed(self):
        reminders = self.app.assistant.reminders
        self.steps("remind me to call mum", {"do": "remind", "text": "call mum", "when": "2099-01-01T10:00"})
        self.assertEqual(len(reminders.pending()), 1)
        self.steps("remove the mum reminder", {"do": "unremind", "text": "mum"})
        self.assertEqual(reminders.pending(), [])

    def project(self, name="Snake game"):
        ident = self.space.store.create(name)
        self.space.store.write(ident, {"index.html": "<p>hi</p>"})
        return ident

    def test_open_a_project_asks_which_and_never_guesses_the_calculator(self):
        self.project("Simple calculator")
        reply = self.space.handle("open a project")
        self.assertIn("Which one", reply)
        self.assertEqual(self.space.ui[-1]["value"], "library")

    def test_projects_lock_rename_and_delete_files_can_be_restored(self):
        ident = self.project()
        self.assertIn("locked", self.space.handle("open project snake game"))
        self.assertEqual(self.space.locked, ident)
        self.assertIn("Renamed", self.space.handle("rename this project to python snake"))
        self.assertEqual(self.space.current, "python-snake")
        self.assertEqual(self.space.locked, "python-snake")
        self.assertEqual(self.space.store.meta("python-snake")["name"], "Python Snake")
        self.space.api("delete", {"project": "python-snake", "name": "index.html"})
        box = self.space.desktop.list("Recycle Bin")[0]["path"]
        self.space.desktop.restore(box)
        self.assertIn("index.html", self.space.store.files("python-snake"))

    def test_browser_commands_follow_the_window_in_front(self):
        self.space.windows = ["workspace"]
        self.space.handle("open browser")
        self.assertEqual((self.space.ui[-1]["do"], self.space.ui[-1]["value"]), ("open", "browser"))
        self.space.windows = ["browser"]
        self.space.handle("open browser")
        self.assertEqual((self.space.ui[-1]["do"], self.space.ui[-1]["value"]), ("desk", "browser"))
        self.space.handle("open new tab and search for red pandas")
        self.assertEqual(self.space.ui[-1]["do"], "browse_new")
        sent = self.web_page("Sign in", "Delete account")

        self.space.handle("scroll down slowly")
        self.assertTrue(self.space.scrolling)
        self.assertEqual(self.space.handle("stop"), "Stopped.")
        self.assertFalse(self.space.scrolling)
        self.assertIn("Sign in", self.space.handle("click sign in"), "the page's own words")
        self.assertIn("yes first", self.space.handle("click delete account"))

    def test_friday_asks_mars_and_he_answers(self):
        self.models.replies = ["Try the other file, partner."]
        self.space.pilot.pause = lambda seconds: None
        self.space.post_message("friday", "MARS, can you help me with this bug?")
        for _ in range(100):
            if self.space.group()["messages"][-1]["who"] == "mars":
                break
            time.sleep(0.02)
        self.assertEqual(self.space.group()["messages"][-1]["text"], "Try the other file, partner.")

    def test_terminal_runs_only_through_the_page(self):
        self.space.api("terminal", {"do": "run", "command": "echo friday-ok"})
        for _ in range(200):
            state = self.space.api("terminal", {"do": "read"})
            if not state["running"] and "Done" in state["output"]:
                break
            time.sleep(0.02)
        self.assertIn("friday-ok", state["output"])

    def finish(self):
        for thread in (self.space.planner.thread,):
            if thread:
                thread.join(5)

    def test_upgrade_asks_twice_before_it_builds(self):
        ident = self.project("Login page")
        self.space.handle("open project login page")
        self.assertIn("How should I upgrade", self.space.handle("upgarade this project"))
        self.space.handle("after login show an expense dashboard")
        self.finish()
        self.assertEqual(self.space.planner.state["stage"], "prompt")
        self.space.handle("yes")
        self.finish()
        self.assertEqual(self.space.planner.state["stage"], "plan")
        self.assertEqual(self.space.store.files(ident), {"index.html": "<p>hi</p>"})
        self.models.replies = ["=== FILE: index.html ===\n<p>dashboard</p>\n=== END ===\nDone."]
        self.assertEqual(self.space.handle("yes"), "On it, Boss.")
        self.wait_for_build()
        self.assertNotEqual(self.space.store.files(ident)["index.html"], "<p>hi</p>")

    def test_merge_makes_a_new_project_and_keeps_both(self):
        first, second = self.project("Expense tracker"), self.project("Calculator")
        self.assertIn("How should I merge", self.space.handle("merge expense tracker and calculator"))
        self.space.api("plan", {"do": "answer", "text": "a calculator button on the dashboard"})
        self.finish()
        self.space.api("plan", {"do": "answer", "text": "yes"})
        self.finish()
        self.space.api("plan", {"do": "answer", "text": "yes"})
        self.wait_for_build()
        self.assertNotIn(self.space.current, {first, second})
        for ident in (first, second):
            self.assertEqual(self.space.store.files(ident), {"index.html": "<p>hi</p>"})

    def test_an_upgrade_can_be_cancelled(self):
        self.project()
        self.space.handle("upgrade")
        self.assertIn("Nothing was changed", self.space.handle("cancel"))
        self.assertFalse(self.space.planner.active)

    def wait_for_build(self):
        for _ in range(500):
            if not self.space.busy:
                return
            time.sleep(0.02)
        self.fail("the build did not finish")

    def test_later_projects_are_adopted_but_deleted_ones_stay_gone(self):
        old, home = self.root / "old", self.root / "home2"
        (old / "one").mkdir(parents=True)
        (home / "Projects").mkdir(parents=True)
        (home / ".adopted").write_text("done")
        desktop.adopt(old, home)  # An earlier version said "done" but copied nothing.
        self.assertTrue((home / "Projects/one").is_dir())
        (home / "Projects/one").rmdir()
        (old / "two").mkdir()
        desktop.adopt(old, home)
        self.assertEqual([p.name for p in (home / "Projects").iterdir()], ["two"])

    def test_logos_come_from_the_cache(self):
        cache = self.root / "icons.json"
        cache.write_text(json.dumps({"paint": "aGk="}))
        self.assertEqual(appicons.logos({"paint": "mspaint"}, cache), {"paint": "data:image/png;base64,aGk="})


if __name__ == "__main__":
    unittest.main()
