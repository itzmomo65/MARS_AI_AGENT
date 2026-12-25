from datetime import datetime
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

from mars.assistant import Assistant, apps, autostart, briefing, contacts, NOT_UNDERSTOOD, files, desktop, vision, web, window, youtube
from mars.desktop.server import create_server
from mars.voice.interfaces import matches_wake_word
from mars.assistant.reminders import Reminders, parse
from mars.assistant.ui import choose, escape
from mars.models import Message, Role
from mars.tools.base import ToolResult
from mars.tools.web import parse_results

NOW = datetime(2026, 12, 24, 11, 0)


class Provider:
    def generate(self, request):
        self.request = request
        return type("R", (), {"message": Message(Role.ASSISTANT, "Short answer.")})()


class Agent:
    def __init__(self):
        self.provider = Provider()

    def execute_tool(self, name, arguments):
        return ToolResult.success_result(name, {"results": [{"title": "T", "url": "https://example.com/a", "snippet": "S"}]})


class AssistantTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "shopping list.txt").write_text("milk and eggs", encoding="utf-8")
        (self.root / "passwords.txt").write_text("x", encoding="utf-8")
        (self.root / "settings.json").write_text(json.dumps({"apps": {"chrome": "chrome"}, "folders": [str(self.root)]}), encoding="utf-8")
        settings = type("S", (), {"data_dir": self.root / "d", "local_base_url": "http://localhost:11434/v1", "local_model": "m", "llm_timeout": 5})()
        app = type("A", (), {"settings": settings, "agent": Agent()})()
        self.assistant = Assistant(app, self.root / "settings.json")

    def say(self, text, source="voice"):
        return self.assistant.handle(text, source)

    def test_ordinary_chat_is_left_to_the_model(self):
        for text in ("tell me a joke", "what time is it", "open the discussion with a question about cats",
                     "remember that the latest version is fine", "explain what a timer interrupt is", "yes"):
            self.assertIsNone(self.say(text), text)

    def test_apps(self):
        with patch.object(desktop, "launch", return_value=None) as launch, patch("webbrowser.open_new_tab", return_value=True):
            self.assertEqual(self.say("Hey Mars, open Chrome, please."), "Opening chrome.")
            launch.assert_called_once_with("chrome")
        installed = {"github desktop": "gh", "camera": "cam", "google chrome": "gc"}
        with patch.object(apps, "installed", return_value=installed), patch.object(apps, "launch", return_value=None) as start:
            self.assertEqual(self.say("open github"), "Opening github desktop.")
            self.assertEqual(self.say("can you open the camera for me?"), "Opening camera.")
            start.assert_called_with("cam")

    def test_only_risky_clicks_need_a_yes(self):
        with patch.object(window, "target", return_value=(7, "Chrome")), patch.object(desktop, "interact", return_value="Clicked.") as act:
            self.assertEqual(self.say("click Sign in"), "Clicked.")
            act.reset_mock()
            self.assertIn("Say yes or no", self.say("click the Send button"))
            act.assert_not_called()
            self.assertEqual(self.say("Yes."), "Clicked.")
            act.assert_called_once_with(7, "click", "send")
            self.assertIsNone(self.say("yes"))

    def test_no_and_changed_topic_drop_the_action(self):
        with patch.object(window, "target", return_value=(7, "Notepad")), patch.object(desktop, "interact") as act:
            self.say("press enter")
            self.assertEqual(self.say("no"), "Cancelled.")
            self.say("press delete")
            self.say("tell me a joke")
            self.assertIsNone(self.say("yes"))
            act.assert_not_called()

    def test_keyboard_and_mouse(self):
        with patch.object(window, "target", return_value=(7, "Editor")), patch.object(desktop, "interact", return_value="Done.") as act:
            self.say("copy")
            act.assert_called_with(7, "keys", "^c")
            with patch.object(window, "move_pointer", return_value="Moved.") as move:
                for text in ("move mouse left 200", "I want you to move the cursor to the left 200 pixels"):
                    self.assertEqual(self.say(text), "Moved.", text)
                    move.assert_called_with(-200, 0)
                self.say("move the mouse to the center of the screen")
                move.assert_called_with(spot="center")
            self.say("press the page down key")
            act.assert_called_with(7, "keys", "{PGDN}")
            self.say("right click")
            act.assert_called_with(7, "mouse", "right")
            act.reset_mock()
            for text in ("press enter", "close window"):
                self.assertIn("Say yes or no", self.say(text), text)
            act.assert_not_called()

    def test_command_windows_always_ask_before_typing(self):
        with patch.object(window, "target", return_value=(7, "Windows PowerShell")), patch.object(desktop, "interact") as act:
            self.assertIn("Say yes or no", self.say("type remove everything"))
            act.assert_not_called()

    def test_natural_phrasing_reaches_typing(self):
        with patch.object(window, "target", return_value=(7, "Notepad")), patch.object(desktop, "interact", return_value="Typed.") as act:
            for text in ("I want you to type good morning.", "Type, type, good morning.", "Mars, can you type, good morning?",
                         "Amos, I am in notepad right now. Can you type good morning in it?"):
                self.assertEqual(self.say(text), "Typed.", text)
                act.assert_called_with(7, "type", "good morning")
            self.say("type python tutorials in the search box")
            act.assert_called_with(7, "search", "python tutorials")

    def test_youtube_in_polite_form_and_chaining(self):
        with patch.object(youtube, "open_home", return_value="h"), patch.object(youtube, "play", return_value="p") as play:
            self.assertEqual(self.say("Can you open YouTube for me?"), "h")
            self.assertEqual(self.say("open yt and play a song"), "p")
            play.assert_called_with("popular songs")
        installed = {"notepad": "np"}
        with patch.object(apps, "installed", return_value=installed), patch.object(desktop, "launch", return_value=None), \
                patch.object(apps, "launch", return_value=None), patch("mars.assistant.sleep"), \
                patch.object(window, "target", return_value=(7, "Notepad")), patch.object(desktop, "interact", return_value="Typed.") as act:
            self.assertEqual(self.say("open notepad and type salt and pepper"), "Opening notepad. Typed.")
            act.assert_called_with(7, "type", "salt and pepper")

    def test_convert_makes_a_new_file_and_keeps_the_original(self):
        source = self.root / "photo.png"
        from PIL import Image
        Image.new("RGB", (4, 4)).save(source)
        (self.root / "photo.pdf").write_bytes(b"old")
        self.assertIn("photo (2).pdf", self.say("convert photo to pdf"))
        self.assertEqual((self.root / "photo.pdf").read_bytes(), b"old")
        self.assertTrue(source.exists())

    def test_quick_screen_read_and_full_analysis(self):
        with patch.object(window, "target", return_value=(7, "Chrome")), patch.object(desktop, "interact", return_value="Inbox; Compose; Sent"):
            self.assertEqual(self.say("read my screen"), "Chrome. I can see: Inbox; Compose; Sent")
            with patch.object(desktop, "grab_screen"), patch.object(vision, "describe", return_value="A mail page.") as look:
                self.assertEqual(self.say("analyse my screen"), "A mail page.")
                look.assert_called_once()

    def test_unrecognised_mouse_command_is_not_given_to_the_model(self):
        self.assertEqual(self.say("move the mouse over there somewhere"), NOT_UNDERSTOOD)

    def test_websites(self):
        self.assertEqual(web.address("wikipedia dot org", False), "https://wikipedia.org")
        with patch("webbrowser.open_new_tab", return_value=True) as browse:
            self.assertEqual(self.say("open gmail"), "Opening gmail.")
            browse.assert_called_with("https://mail.google.com")
            self.say("go to the anna university website")
            browse.assert_called_with("https://www.google.com/search?q=anna+university")
            self.assertIsNone(self.say("go to bed"))

    def test_other_websites_cannot_command_the_local_server(self):
        server = create_server(type("A", (), {"history": type("H", (), {"items": lambda self: []})()})(), port=0)
        self.addCleanup(server.server_close)
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}/api/history"
        self.assertEqual(urlopen(url).status, 200)
        for headers in ({"Origin": "https://evil.example"}, {"Host": "evil.example"}):
            with self.assertRaises(HTTPError) as caught:
                urlopen(Request(url, headers=headers))
            self.assertEqual(caught.exception.code, 403)

    def test_files_stay_inside_folders_and_skip_private_ones(self):
        self.assertIn("milk and eggs", self.say("read the file shopping list"))
        self.assertIn("no file", self.say("find file passwords"))
        self.assertIn("Short answer.", self.say("summarize file shopping"))

    def test_web_answer_uses_model_without_tools(self):
        self.assertEqual(self.say("search for Mars rover news"), "Short answer. (Source: example.com)")
        self.assertEqual(self.assistant.app.agent.provider.request.available_tools, ())

    def test_reminders(self):
        self.assertEqual(parse("remind me in 10 minutes to drink water", NOW), (datetime(2026, 12, 24, 11, 10), "Reminder: drink water."))
        self.assertEqual(parse("remind me to call amma at 6 p.m.", NOW), (datetime(2026, 12, 24, 18, 0), "Reminder: call amma."))
        self.assertEqual(parse("remind me at 9 to sleep", NOW)[0], datetime(2026, 12, 24, 21, 0))
        self.assertEqual(parse("set a timer for five minutes", NOW)[0], datetime(2026, 12, 24, 11, 5))
        self.assertEqual(parse("set a 2 minute timer", NOW)[0], datetime(2026, 12, 24, 11, 2))
        store = Reminders(self.root / "r.json")
        store.add(NOW, "one")
        again = Reminders(self.root / "r.json")
        self.assertEqual(again.take_due(NOW), ["one"])
        self.assertEqual(again.pending(), [])

    def test_reminders_for_tomorrow_and_dates(self):
        self.assertEqual(parse("remind me tomorrow at 9 am to call amma", NOW), (datetime(2026, 12, 25, 9, 0), "Reminder: call amma."))
        self.assertEqual(parse("remind me to pay rent tomorrow", NOW), (datetime(2026, 12, 25, 9, 0), "Reminder: pay rent."))
        self.assertEqual(parse("remind me on 5th january at 6 p.m. to renew", NOW), (datetime(2027, 1, 5, 18, 0), "Reminder: renew."))
        self.assertEqual(parse("remind me at 18:30 on december 31 about the party", NOW), (datetime(2026, 12, 31, 18, 30), "Reminder: the party."))
        with self.assertRaises(ValueError):
            parse("remind me on 31 april to x", NOW)
        self.assertIn("Say it like", self.say("remind me on 31 april to x"))

    def test_pdf_text_and_damaged_pdf(self):
        stream = b"BT /F1 12 Tf 20 100 Td (Invoice total 500) Tj ET"
        parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
                 b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Resources<</Font<</F1 4 0 R>>>>/Contents 5 0 R>>",
                 b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
                 b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream)]
        body, offsets = b"%PDF-1.4\n", []
        for number, part in enumerate(parts, 1):
            offsets.append(len(body))
            body += b"%d 0 obj%s endobj\n" % (number, part)
        table = b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
        body += b"xref\n0 6\n0000000000 65535 f \n" + table + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(body)
        (self.root / "bill.pdf").write_bytes(body)
        (self.root / "broken.pdf").write_bytes(b"not a pdf")
        self.assertIn("Invoice total 500", self.say("read the file bill"))
        self.assertIn("damaged", self.say("read the file broken"))

    def configure(self, **values):
        path = self.root / "settings.json"
        current = json.loads(path.read_text(encoding="utf-8"))
        current.update(values)
        path.write_text(json.dumps(current), encoding="utf-8")

    def test_routine_runs_steps_and_cannot_answer_its_own_question(self):
        self.configure(routines={"start work": ["type hello", "press enter", "yes", "copy"]})
        with patch.object(window, "target", return_value=(7, "Notepad")), patch.object(desktop, "interact", return_value="Done.") as act:
            self.assertIn("Say yes or no", self.say("start work"))
            self.assertEqual(act.call_count, 1)
            self.say("yes")
            self.assertEqual([c.args[2] for c in act.call_args_list], ["hello", "{ENTER}", "^c"])

    def test_planned_task_waits_for_yes_and_rejects_unknown_steps(self):
        provider = self.assistant.app.agent.provider
        def answer(text):
            provider.generate = lambda request: type("R", (), {"message": Message(Role.ASSISTANT, text)})()
        answer('Sure: ["type hi", "copy"]')
        with patch.object(window, "target", return_value=(7, "Notepad")), patch.object(desktop, "interact", return_value="Done.") as act:
            self.assertIn("My plan: 1. type hi; 2. copy", self.say("do this: greet and copy"))
            act.assert_not_called()
            self.say("yes")
            self.assertEqual(act.call_count, 2)
            for bad in ('["format the disk now"]', '["yes"]', "no idea"):
                answer(bad)
                self.assertIn("couldn't turn that", self.say("do this: something"))

    def test_messages_are_drafted_and_sending_needs_a_yes(self):
        self.configure(contacts={"amma": {"phone": "+91 90000 00000"}})
        with patch.object(desktop, "launch", return_value=None) as launch:
            self.assertIn("say send it", self.say("send a WhatsApp to Amma saying I'll be late"))
            self.assertEqual(launch.call_args.args[0], "whatsapp://send?phone=919000000000&text=I%27ll%20be%20late")
        with patch.object(contacts, "default_places", return_value=[]):
            self.assertIn("no email", self.say("email amma saying hello"))
        with patch.object(window, "target", return_value=(7, "Notepad")), patch.object(desktop, "interact") as act:
            self.assertIn("did not send", self.say("send it"))
        with patch.object(window, "target", return_value=(7, "WhatsApp")), patch.object(desktop, "interact", return_value="Done.") as act:
            self.assertIn("Say yes or no".lower(), self.say("send it").lower())
            act.assert_not_called()
            self.say("yes")
            act.assert_called_once_with(7, "keys", "{ENTER}")

    def test_misheard_open_still_opens_and_types(self):
        handled = []
        with patch.object(apps, "installed", return_value={"notepad": "id"}), patch.object(apps, "launch") as launch, \
                patch.object(window, "target", return_value=(1, "Untitled - Notepad")), patch("mars.assistant.sleep"), \
                patch.object(desktop, "interact", side_effect=lambda h, kind, value: handled.append((kind, value)) or "Typed."):
            self.say("on that notepad and type arrow")
        launch.assert_called_once_with("id")
        self.assertEqual(handled, [("type", "arrow")])
        self.assertIn("did nothing", self.say("go notepad then type hi"))
        self.assertIsNone(self.assistant.handle("how do I type in notepad", "voice"))

    def test_screenshot_photo_and_search_phrases(self):
        with patch.object(desktop, "screenshot", return_value="shot.png") as shot:
            self.assertIn("shot.png", self.say("Take a screenshot of the screen."))
            shot.assert_called_once()
        self.assertIn("screenshots", self.say("where is the screenshots saved"))
        with patch.object(desktop, "launch"), patch("mars.assistant.sleep"), patch.object(desktop, "interact") as press, \
                patch.object(desktop, "foreground_window", return_value=(3, "Camera")):
            self.assertIn("shutter", self.say("take a photo"))
            press.assert_called_once_with(3, "keys", "{ENTER}")
        with patch.object(desktop, "launch"), patch("mars.assistant.sleep"), patch.object(desktop, "interact") as press, \
                patch.object(desktop, "foreground_window", return_value=(3, "Word")):
            self.assertIn("did not take", self.say("take a photo"))
            press.assert_not_called()
        with patch.object(window, "target", return_value=(1, "YouTube - Google Chrome")), patch.object(youtube, "search", return_value="yt") as find:
            self.assertEqual(self.say("I will search for Mr. Beast video."), "yt")
            find.assert_called_once_with("Mr. Beast video")
        failed = type("R", (), {"success": False, "output": {}})()
        with patch.object(self.assistant.app.agent, "execute_tool", return_value=failed), patch("webbrowser.open_new_tab", return_value=True) as browse:
            self.assertIn("Google results", self.say("search for Anirudh songs"))
            browse.assert_called_once_with("https://www.google.com/search?q=Anirudh+songs")

    def test_google_contacts_export(self):
        path = self.root / "contacts.csv"
        path.write_text("First Name,Last Name,Phone 1 - Value,E-mail 1 - Value\n"
                        "Ravi,Kumar,098765 43210 ::: 11111,ravi@example.com\nRavi,Shankar,+44 20 7946 0000,\n", encoding="utf-8")
        people = contacts.load([path])
        self.assertEqual(contacts.find("kumar", people, "phone"), ("ravi kumar", "919876543210"))
        self.assertEqual(people["ravi shankar"]["phone"], "442079460000")
        with self.assertRaises(RuntimeError):
            contacts.find("ravi", people, "phone")
        with patch.object(contacts, "default_places", return_value=[path]), patch.object(desktop, "launch", return_value=None) as launch:
            self.assertIn("ravi kumar", self.say("message Kumar saying hi"))
            self.assertIn("phone=919876543210", launch.call_args.args[0])

    def test_briefing_survives_a_source_failing(self):
        with patch.object(briefing, "weather", side_effect=OSError), patch.object(briefing, "today", return_value="Today: standup."), \
                patch.object(briefing, "headlines", return_value=["A"]):
            reply = self.say("brief me")
        for part in ("couldn't get the weather", "standup", "Headlines: A", "No reminders"):
            self.assertIn(part, reply)

    def test_calendar_repeats(self):
        text = ("BEGIN:VEVENT\nDTSTART:20261203T090000\nRRULE:FREQ=WEEKLY;BYDAY=TH\nSUMMARY:Class\nEND:VEVENT\n"
                "BEGIN:VEVENT\nDTSTART;VALUE=DATE:20001224\nRRULE:FREQ=YEARLY\nSUMMARY:Birth\n day\nEND:VEVENT\n"
                "BEGIN:VEVENT\nDTSTART:20261201T100000\nRRULE:FREQ=DAILY;COUNT=3\nSUMMARY:Old\nEND:VEVENT")
        self.assertEqual(briefing.events_on(text, NOW.date()), ["All day: Birthday", "9:00 AM: Class"])

    def test_startup_script_keeps_only_safe_settings(self):
        text = autostart.script(Path("py'w.exe"), Path("Mars"), {"MARS_LOCAL_MODEL": "m", "OPENAI_API_KEY": "secret"})
        self.assertIn("$env:MARS_LOCAL_MODEL='m'", text)
        self.assertIn("'py''w.exe'", text)
        self.assertNotIn("secret", text)

    def test_click_target_and_typing_are_safe(self):
        self.assertEqual(choose(["Send feedback", "Send"], "send"), 1)
        with self.assertRaises(RuntimeError):
            choose(["Delete all", "Delete one"], "delete")
        self.assertEqual(escape("a+b(c)"), "a{+}b{(}c{)}")

    def test_search_results_unwrap_redirect_links(self):
        body = ('<a rel="nofollow" class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fx&amp;rut=1">A <b>title</b></a>'
                '<a class="result__snippet" href="#">Some <b>text</b></a>')
        self.assertEqual(parse_results(body), [{"title": "A title", "url": "https://example.com/x", "snippet": "Some text"}])


if __name__ == "__main__":
    unittest.main()


class WakeAndYouTubeTests(unittest.TestCase):
    def test_common_spellings_of_arise_wake(self):
        for heard in ("Arise, Mars.", "A rise Mars", "arise", "Arize Mars", "Rise, Mars", "A rice mars"):
            self.assertTrue(matches_wake_word("arise", heard), heard)
        for heard in ("The sunrise is nice", "Mars is red", "he raised a concern", "prices rise every year"):
            self.assertFalse(matches_wake_word("arise", heard), heard)

    def test_youtube_commands(self):
        app = type("A", (), {"agent": Agent(), "settings": type("S", (), {"data_dir": Path(tempfile.mkdtemp())})()})()
        assistant = Assistant(app)
        with patch.object(youtube, "play", return_value="p") as play, patch.object(youtube, "open_home", return_value="h"):
            for text in ("play karu karu on youtube", '"Play karu karu on YT."', "open youtube and play karu karu"):
                self.assertEqual(assistant.handle(text, "voice"), "p", text)
                play.assert_called_with("karu karu")
            self.assertEqual(assistant.handle("open yt", "voice"), "h")
            self.assertIsNone(assistant.parse("play a game with me"))

    def test_top_video_is_found(self):
        self.assertEqual(youtube.first_video('x"videoRenderer":{"videoId":"abc-DEF_123","t":1}'), "abc-DEF_123")
