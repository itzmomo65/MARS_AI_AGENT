from pathlib import Path
import json
import tempfile
from threading import Thread
from time import sleep
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from mars.desktop.server import create_server
from mars.workspace import NEW_THING, Workspace
from mars.workspace.checks import check, parse_files
from mars.workspace.models import read_stream
from mars.workspace.store import safe_name

BROKEN = "=== FILE: index.html ===\n<h1>Todo</h1><script>let x = ;</script>\n=== END ===\n"
FIXED = "=== FILE: index.html ===\n```html\n<h1>Todo</h1><script>let x = 1;</script>\n```\n=== END ===\n"


class FakeModels:
    def __init__(self):
        self.asked, self.coder = [], [BROKEN, FIXED]

    def ask(self, role, system, prompt, *, image=None, online=True, skip=""):
        self.asked.append((role, prompt))
        if role == "coder":
            return self.coder.pop(0) if self.coder else FIXED, "fake"
        return {"architect": "1. index.html: write the page", "optimizer": "A small app.", "auditor": "No problems.",
                "learner": "CAUSE: bad script\nRULE: Close your script tags.", "screen": "Looks fine"}[role], "fake"

    def key(self, provider="nvidia"):
        return ""

    def choose(self, state, instructions, options):
        return None


class Assistant:
    def handle(self, text, source):
        return "Opening notepad." if text == "open notepad" else None


class App:
    hands_free_service = None
    assistant = Assistant()

    def __init__(self, root):
        self.settings = type("S", (), {"data_dir": root, "voice_enabled": False, "local_base_url": "", "local_model": "m"})()
        self.history = type("H", (), {"items": lambda self: []})()


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = App(self.root)
        self.models = FakeModels()
        self.space = self.app.workspace = Workspace(self.app, self.root / "ws", self.models)
        hidden = patch("mars.workspace.browser.inspect", return_value=([], None, False))
        hidden.start()
        self.addCleanup(hidden.stop)

    def wait(self):
        for _ in range(400):
            if not self.space.busy:
                return
            sleep(0.02)
        self.fail("build did not finish")

    def test_build_fixes_its_error_learns_and_resumes(self):
        self.assertEqual(self.space.handle("Friday, build a to-do app"), "On it, Boss.")
        self.wait()
        ident = self.space.current
        self.assertEqual(self.space.store.files(ident)["index.html"], "<h1>Todo</h1><script>let x = 1;</script>\n")
        self.assertEqual(self.space.store.notes("lessons"), ["Close your script tags."])
        again = Workspace(self.app, self.root / "ws", self.models)
        self.assertEqual(again.state()["current"], ident)
        self.assertTrue(again.state()["chat"])
        # A change edits the same project and can be undone.
        self.models.coder = ["=== FILE: index.html ===\n<h1>Blue</h1>\n=== END ===\n"]
        self.space.handle("make the page blue")
        self.wait()
        self.assertEqual((self.space.current, len(self.space.store.list())), (ident, 1))
        self.assertIn("Close your script tags.", [p for r, p in self.models.asked if r == "coder"][-1])
        self.assertTrue(self.space.store.undo(ident))
        self.assertIn("Todo", self.space.store.files(ident)["index.html"])
        self.space.store.save_skill(ident, "todo list")
        self.assertEqual(self.space.store.matching_skill("build a to-do list app")["name"], "todo-list")

    def test_commands_facts_mute_and_presence(self):
        self.assertEqual(self.space.handle("open notepad", "voice"), "Opening notepad.")
        self.space.handle("remember that I like dark themes")
        self.assertIn("dark themes", self.space.personality())
        self.assertFalse(self.space.listening())
        self.space.api("enter", {})
        self.assertTrue(self.space.listening())
        self.space.handle("Friday mute", "voice")
        self.assertFalse(self.space.listening())
        self.space.api("enter", {})
        self.space.handle("close workspace", "voice")
        self.space.state()
        self.assertFalse(self.space.active())
        self.assertTrue(NEW_THING.match("make me a simple snake game"))
        self.assertFalse(NEW_THING.match("make a button on the page"))

    def test_unsafe_names_and_checks(self):
        for bad in ("../x.py", "/etc/x", "C:\\x", ".mars/project.json", "a/CON.txt"):
            with self.assertRaises(ValueError):
                safe_name(bad)
        self.assertEqual(parse_files(FIXED)["index.html"], "<h1>Todo</h1><script>let x = 1;</script>\n")
        self.assertTrue(check({"main.py": "def (:"}))
        self.assertTrue(check({"index.html": '<script src="app.js"></script>'}))
        self.assertFalse(check({"index.html": '<script src="app.js"></script>', "app.js": "import x from './y.js';\n"}))
        self.assertEqual(read_stream([b'data: {"choices":[{"delta":{"reasoning_content":"hm"}}]}\n',
                                      b'data: {"choices":[{"delta":{"content":"<think>a</think>ok"}}]}\n', b"data: [DONE]\n"]), "ok")

    def test_python_runs_without_secrets(self):
        ident = self.space.store.create("script")
        self.space.store.write(ident, {"main.py": "import os\nprint('hi', os.getenv('MARS_NVIDIA_API_KEY'))\n"})
        with patch.dict("os.environ", {"MARS_NVIDIA_API_KEY": "nvapi-secret"}):
            self.assertIn("hi None", self.space.run(ident))

    def test_server_needs_the_header_and_serves_projects_apart(self):
        server = create_server(self.app, port=0)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}"
        self.assertIn(b"FRIDAY", urlopen(base + "/workspace").read())

        def post(headers):
            return urlopen(Request(base + "/api/workspace/new", data=b'{"name":"demo"}', headers=headers))

        for headers in ({}, {"X-MARS": "1", "Origin": "http://127.0.0.1:8800"}):
            with self.assertRaises(HTTPError) as caught:
                post(headers)
            self.assertEqual(caught.exception.code, 403)
        self.assertEqual(json.load(post({"X-MARS": "1"}))["current"], "demo")
        self.space.store.write("demo", {"index.html": "<p>ok</p>"})
        with patch("webbrowser.open", return_value=True):
            url = self.space.run("demo").split()[-1]
        self.assertIn(b"ok", urlopen(url).read())
        with self.assertRaises(HTTPError):
            urlopen(url.replace("index.html", "%2Emars/project.json"))


    def test_activity_cards_viewer_and_editing(self):
        self.space.handle("build a to-do app")
        self.wait()
        ident = self.space.current
        state = self.space.state()
        cards = [s for s in state["steps"] if s["kind"] == "file"]
        self.assertEqual([c["title"] for c in cards], ["Created index.html", "Edited index.html"])
        self.assertEqual((cards[1]["added"], cards[1]["removed"]), (1, 1))
        self.assertFalse([s for s in state["steps"] if s["state"] == "working"])
        self.assertEqual(state["last_file"], "index.html")
        self.space.api("save", {"project": ident, "name": "index.html", "content": "<h1>Mine</h1>\r\n"})
        rows = self.space.api("view", {"project": ident, "name": "index.html"})["rows"]
        self.assertIn(["+", "<h1>Mine</h1>"], rows)
        self.assertEqual(self.space.state()["steps"][-1]["title"], "You: Edited index.html")
        self.space.api("delete", {"project": ident, "name": "index.html"})
        self.assertNotIn("index.html", self.space.store.files(ident))
        self.space.api("undo", {"project": ident})
        self.assertEqual(self.space.store.files(ident)["index.html"], "<h1>Mine</h1>\n")
        for body in ({"name": "../out.txt", "content": "x"}, {"name": ".mars/project.json", "content": "x"}):
            with self.assertRaises(ValueError):
                self.space.api("save", {"project": ident, **body})

    def test_live_typing_and_own_window(self):
        self.space.stream("Sure\n=== FILE: a.py ===\nprint(1)\n")
        self.assertEqual(self.space.live, {"file": "a.py", "text": "print(1)\n"})
        seen = []
        list_of_parts = [b'data: {"choices":[{"delta":{"content":"ab"}}]}', b'data: {"choices":[{"delta":{"content":"c"}}]}']
        self.assertEqual(read_stream(list_of_parts, listener=seen.append), "abc")
        self.assertEqual(seen, ["ab", "abc"])
        opened = []
        self.space.url, self.space.window = "http://127.0.0.1:1/", opened.append
        self.space.open()
        self.assertEqual(opened, ["http://127.0.0.1:1/workspace"])
        self.space.window = None
        with patch("mars.workspace.browser.find", return_value="edge"), patch("subprocess.Popen") as popen:
            self.space.open()
        self.assertIn("--app=http://127.0.0.1:1/workspace", popen.call_args[0][0])


    def test_voice_arranges_the_screen(self):
        for said in ("open code", "Friday, show me the coder", "close the browser block", "friday move to the top left",
                     "move the core to the centre", "change theme to rose", "use the pearl theme", "close all blocks"):
            self.assertIn("Boss", self.space.handle(said), said)
        self.assertEqual([(u["do"], u["value"]) for u in self.space.ui],
                         [("open", "code"), ("open", "agent-coder"), ("close", "browser"), ("core", "top-left"),
                          ("core", "center"), ("theme", "rose"), ("theme", "pearl"), ("close_all", "")])
        before = len(self.space.ui)
        self.assertEqual(self.space.handle("open notepad"), "Opening notepad.")
        self.assertIsNone(self.space.screen_command("move left"))
        self.assertIsNone(self.space.screen_command("open youtube"))
        self.assertEqual(len(self.space.ui), before)

    def test_app_window_is_told_which_pages_to_show(self):
        from mars.desktop.launcher import _serve_shell
        self.space._entered = True
        with patch("builtins.print") as printed:
            _serve_shell(self.app, "http://127.0.0.1:5/", ["closed friday\n"])
        printed.assert_called_with("MARS_URL=http://127.0.0.1:5/", flush=True)
        self.assertFalse(self.space._entered)


    def test_window_messages_are_read_without_waiting_inside_a_read(self):
        import os
        from mars.desktop.launcher import _pipe_lines
        read, write = os.pipe()
        self.addCleanup(os.close, read)
        os.write(write, b"closed fri")
        answers = [10, 0, 4, None]  # Some bytes, nothing yet, the rest, then the window has gone.

        def waiting():
            ready = answers.pop(0)
            if ready == 0:
                os.write(write, b"day\n")
                os.close(write)
            return ready

        self.assertEqual(list(_pipe_lines(read, waiting, pause=0)), ["closed friday"])


class FridayVoiceTests(unittest.TestCase):
    def test_no_wake_word_and_no_listening_to_herself(self):
        from mars.voice.handsfree import HandsFreeVoiceService

        heard, spoken = [], []
        microphone = type("M", (), {"start": lambda s: None, "stop": lambda s: None, "capture": lambda s, t: "audio"})()
        pipeline = type("P", (), {
            "microphone": microphone, "silence_timeout": 0.5,
            "stt": type("S", (), {"transcribe": lambda s, a: "open notepad"})(),
            "tts": type("T", (), {"speak": lambda s, t: spoken.append(t)})(),
            "on_text": lambda s, t: heard.append(t) or "Opening notepad.",
        })()
        space = type("W", (), {"muted": False, "spoke_at": 0.0, "talking": False,
                               "listening": lambda s: not s.muted, "speaking_now": lambda s: s.talking})()
        service = HandsFreeVoiceService(pipeline, None)
        service.workspace = space
        service._friday_turn()
        self.assertEqual((heard, spoken), (["open notepad"], ["Opening notepad."]))
        space.spoke_at = float("inf")  # She spoke while the microphone was open.
        service._friday_turn()
        space.spoke_at, space.talking = 0.0, True
        service._friday_turn()
        self.assertEqual(len(heard), 1)


class AgentTests(WorkspaceTests):
    test_build_fixes_its_error_learns_and_resumes = test_commands_facts_mute_and_presence = None
    test_unsafe_names_and_checks = test_python_runs_without_secrets = test_server_needs_the_header_and_serves_projects_apart = None

    def test_all_agents_report_and_write_plan_and_state(self):
        self.models.coder = [FIXED]
        self.space.handle("build a to-do app")
        self.wait()
        states = {a["id"]: a["state"] for a in self.space.state()["agents"]}
        self.assertEqual(states["screen"], "skipped")
        self.assertEqual([states[k] for k in ("optimizer", "architect", "coder", "tester", "manager")], ["done"] * 5)
        files = self.space.store.files(self.space.current)
        self.assertIn("- [x] index.html", files["PLAN.md"])
        self.assertIn("index.html", files["PROJECT_STATE.md"])
        self.assertIn("+<h1>Todo</h1>", self.space.state()["diff"])

    def test_gives_up_after_five_loops_and_asks_for_a_hint(self):
        self.models.coder = [BROKEN] * 20
        self.space.handle("build a to-do app")
        self.wait()
        self.assertEqual(len([r for r, _ in self.models.asked if r == "learner"]), 5)
        self.assertIn("hint", self.space.state()["chat"][-1]["text"])

    def test_python_is_run_only_with_permission_and_a_crash_is_fixed(self):
        crash, good = ("=== FILE: main.py ===\nraise SystemExit(3)\n=== END ===\n", "=== FILE: main.py ===\nprint(1)\n=== END ===\n")
        ident = self.space.store.create("counter")
        self.space.current, self.models.coder = ident, [crash]
        self.space.handle("add a counter")
        self.wait()
        self.assertIn("auto-run is off", " ".join(e["text"] for e in self.space.store.meta(ident)["chat"]))
        self.space.api("autorun", {"on": True})
        self.models.coder = [crash, good]
        self.space.handle("change the counter")
        self.wait()
        self.assertEqual(self.space.store.files(ident)["main.py"], "print(1)\n")

    def test_imported_skill_guides_the_coder(self):
        self.space.api("import_skill", {"name": "SKILL.md", "text": "---\nname: snake rules\n---\nSnake moves on a grid."})
        self.models.coder = [FIXED]
        self.space.handle("build a snake thing")
        self.wait()
        self.assertIn("Snake moves on a grid.", [p for r, p in self.models.asked if r == "coder"][-1])


class ModelTests(unittest.TestCase):
    def test_switches_provider_at_the_limit_and_keeps_private_work_local(self):
        from mars.workspace.models import Models

        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {"LOCALAPPDATA": folder,
                "MARS_NVIDIA_API_KEY": "nvapi-" + "a" * 30, "MARS_GOOGLE_API_KEY": "g" * 30}):
            models, urls = Models(Path(folder), "http://127.0.0.1:11434", "local-model"), []

            def fake(request, timeout):
                urls.append(request.full_url)
                if "nvidia" in request.full_url:
                    raise HTTPError(request.full_url, 429, "busy", {}, None)
                return Stream([b'data: {"choices":[{"delta":{"content":"<thought>x</thought>hi"}}]}\n'])

            with patch("mars.workspace.models.urlopen", fake):
                self.assertEqual(models.ask("architect", "s", "p"), ("hi", "gemma-4-31b-it"))
                with patch.object(models, "_local", return_value="mine"):
                    self.assertEqual(models.ask("coder", "s", "p")[1], "gemma-4-31b-it")
                    self.assertEqual(models.ask("architect", "s", "p", online=False)[0], "mine")
            self.assertEqual(sum("nvidia" in u for u in urls), 1)  # Left alone after saying it is full.


class KeyTestTests(unittest.TestCase):
    def test_retries_a_busy_server_and_reports_what_the_service_said(self):
        from io import BytesIO
        from mars.workspace.models import Models

        key = "nvapi-" + "a" * 30
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {"LOCALAPPDATA": folder,
                "MARS_NVIDIA_API_KEY": key, "MARS_GOOGLE_API_KEY": "g" * 30}):
            tries = []

            def fake(request, timeout):
                tries.append(request.full_url)
                if "google" in request.full_url:
                    if sum("google" in u for u in tries) == 1:
                        raise HTTPError(request.full_url, 503, "busy", {}, None)
                    return Stream([b'data: {"choices":[{"delta":{"content":"OK"}}]}\n'])
                raise HTTPError(request.full_url, 404, "no", {}, BytesIO(f'{{"detail":"Not found for account {key}"}}'.encode()))

            with patch("mars.workspace.models.urlopen", fake), patch("mars.workspace.models.sleep"):
                report = Models(Path(folder), "http://127.0.0.1:11434", "m").test()
            self.assertIn("WORKS   gemma-4-31b-it", report)
            self.assertIn("model not available: Not found for account [key]", report)
            self.assertNotIn(key, report)

    def test_extra_models_are_used_only_after_they_answer(self):
        from mars.workspace.models import FLASH, KIMI, MINIMAX, Models

        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {"LOCALAPPDATA": folder,
                "MARS_NVIDIA_API_KEY": "nvapi-" + "a" * 30, "MARS_GOOGLE_API_KEY": "g" * 30}):
            models = Models(Path(folder), "http://127.0.0.1:11434", "m")
            self.assertNotIn(MINIMAX, models.roles()["coder"])
            ok = lambda request, timeout: Stream([b'data: {"choices":[{"delta":{"content":"OK"}}]}\n'])
            with patch("mars.workspace.models.urlopen", ok):
                models.test()
            coder = models.roles()["coder"]
            self.assertEqual(coder[:2], [FLASH, KIMI])
            self.assertIn(MINIMAX, coder)


class OpenRouterTests(unittest.TestCase):
    def test_key_stays_with_openrouter_and_stream_errors_count_as_failures(self):
        from mars.workspace.models import OR_GLM, Models

        key = "sk-or-" + "b" * 40
        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {"LOCALAPPDATA": folder,
                "MARS_NVIDIA_API_KEY": "", "MARS_GOOGLE_API_KEY": "", "MARS_OPENROUTER_API_KEY": ""}):
            models, seen = Models(Path(folder), "http://127.0.0.1:11434", "m"), []
            with self.assertRaises(ValueError):
                models.save_key("nvapi-" + "a" * 30, "openrouter")
            models.save_key(key, "openrouter")

            def fake(request, timeout):
                seen.append((request.full_url, request.get_header("Authorization")))
                if b"glm-5.3:free" in request.data:
                    return Stream([b'data: {"choices":[{"delta":{"content":"OK"}}]}\n'])
                return Stream([b'data: {"error":{"message":"no endpoints"}}\n'])

            with patch("mars.workspace.models.urlopen", fake):
                report = models.test()
            self.assertIn("WORKS   z-ai/glm-5.3:free", report)
            self.assertIn("no endpoints", report)
            self.assertTrue(all("openrouter.ai" in url and auth == f"Bearer {key}" for url, auth in seen))
            self.assertEqual(models.roles()["coder"][0], OR_GLM)


class SpeedTests(unittest.TestCase):
    def test_models_are_tested_together_and_endless_streams_stop(self):
        from time import monotonic, sleep
        from mars.workspace.models import Models, read_stream

        with tempfile.TemporaryDirectory() as folder, patch.dict("os.environ", {"LOCALAPPDATA": folder,
                "MARS_NVIDIA_API_KEY": "nvapi-" + "a" * 30, "MARS_GOOGLE_API_KEY": "g" * 30}):
            def slow(request, timeout):
                sleep(0.3)
                return Stream([b'data: {"choices":[{"delta":{"content":"OK"}}]}\n'])

            with patch("mars.workspace.models.urlopen", slow):
                started = monotonic()
                Models(Path(folder), "http://127.0.0.1:11434", "m").test()
            self.assertLess(monotonic() - started, 1.5)
        with self.assertRaises(ValueError):
            read_stream([b": still working\n"], deadline=0)


class Stream(list):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class BrowserTests(unittest.TestCase):
    def test_hidden_browser_finds_a_runtime_error(self):
        from mars.workspace import browser

        if not browser.find():
            self.skipTest("no Chrome or Edge")
        errors, _, tested = browser.inspect({"index.html": "<h1>x</h1><script src='a.js'></script>", "a.js": "missing();"})
        self.assertTrue(tested)
        self.assertIn("missing", errors[0])
        self.assertEqual(browser.inspect({"index.html": "<p>fine</p>"})[0], [])
