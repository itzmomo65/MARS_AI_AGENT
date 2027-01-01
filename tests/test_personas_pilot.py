import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

from mars.assistant import Assistant, ui
from mars.assistant.pilot import Pilot, read_action
from mars.voice import personas


class VoiceTests(unittest.TestCase):
    def test_named_lines_get_their_own_speaker(self):
        said = personas.lines("MARS: Hello.\nStill me.\nFRIDAY: Hi.", "friday")
        self.assertEqual(said, [("mars", "Hello. Still me."), ("friday", "Hi.")])
        self.assertEqual(personas.lines("Plain reply", "friday"), [("friday", "Plain reply")])

    def test_each_gets_a_windows_voice_without_the_download(self):
        voices = []
        for name, gender in (("Microsoft David Desktop", "Male"), ("Microsoft Zira Desktop", "Female")):
            voice = MagicMock()
            voice.VoiceInfo.Name, voice.VoiceInfo.Gender, voice.Enabled = name, gender, True
            voices.append(voice)
        engine = MagicMock(spec=["GetInstalledVoices", "SelectVoice", "Speak"])
        engine.GetInstalledVoices.return_value = voices
        speech = personas.PersonaVoice()
        speech._engine, speech._backend = engine, "windows_sapi_system_speech"
        with patch.object(personas, "piper_model", return_value=None):
            speech.speak("MARS: one\nFRIDAY: two")
        self.assertEqual([c.args[0] for c in engine.SelectVoice.call_args_list],
                         ["Microsoft David Desktop", "Microsoft Zira Desktop"])


class ByNameTests(unittest.TestCase):
    def test_friday_and_mars_answer_as_themselves(self):
        from mars.config import Settings
        from mars.desktop.application import create_application

        with TemporaryDirectory() as folder:
            app = create_application(Settings(data_dir=Path(folder)))
            with patch.object(app.workspace.models, "ask", return_value=("Hi Boss.", "m")) as ask:
                reply = app.chat("Friday, how are you?", speak=False)["message"]
            self.assertEqual(reply, "FRIDAY: Hi Boss.")
            self.assertIn("MARS", ask.call_args.args[1])


class ChatListTests(unittest.TestCase):
    def test_never_guesses_between_two_people(self):
        self.assertEqual(ui.match_chat(["Ravi Kumar\nhello", "Ravi\nyo"], "ravi"), 1)
        with self.assertRaises(RuntimeError):
            ui.match_chat(["Ravi Kumar", "Ravi Teja"], "ravi")
        with self.assertRaises(RuntimeError):
            ui.match_chat(["Anil"], "ravi")


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.app = MagicMock()
        self.app.settings.data_dir = Path(self.folder.name)
        self.app.workspace.active.return_value = False
        self.assistant = Assistant(self.app, Path(self.folder.name) / "settings.json")
        self.addCleanup(self.folder.cleanup)

    def run_pilot(self, replies, items):
        self.app.workspace.models.ask.side_effect = [(r, "m") for r in replies]
        done = []

        def interact(handle, action, value=""):
            if action == "elements":
                return json.dumps(items)
            done.append((action, value))
            return "ok"

        with patch("mars.assistant.pilot.window.target", return_value=(5, "Store")), \
                patch("mars.assistant.pilot.desktop.interact", side_effect=interact), patch("mars.assistant.pilot.sleep"):
            reply = self.assistant.handle("pilot find a mouse", "voice")
            self.assistant.pilot.thread.join(5)
            yield reply, done

    def test_clicks_and_types_then_finishes(self):
        items = [{"type": "Edit", "name": "Search", "at": [10, 20], "password": False}]
        for reply, done in self.run_pilot(['{"do":"type","n":1,"text":"mouse"}', '{"do":"keys","text":"enter"}', '{"do":"done","text":"Listed."}'], items):
            self.assertIn("On it", reply)
            self.assertEqual(done, [("tap", "10,20"), ("type", "mouse"), ("keys", "{ENTER}")])
        self.assertIn("done", self.app.announce.call_args.args[0])

    def test_a_payment_button_waits_for_yes(self):
        items = [{"type": "Button", "name": "Buy now", "at": [1, 9], "password": False}]
        for _, done in self.run_pilot(['{"do":"click","n":1}', '{"do":"done"}'], items):
            self.assertEqual(done, [])
            self.assertIn("yes or no", self.app.announce.call_args.args[0])
            self.assertEqual(self.assistant.handle("yes", "voice"), "Done. Carrying on.")
            self.assistant.pilot.thread.join(5)
            self.assertEqual(done, [("tap", "1,9")])

    def test_no_cancels_and_password_boxes_are_left_alone(self):
        items = [{"type": "Edit", "name": "Password", "at": [1, 1], "password": True}]
        for _, done in self.run_pilot(['{"do":"type","n":1,"text":"x"}'], items):
            self.assertEqual(done, [])
        self.assertIn("password", self.app.announce.call_args.args[0])
        self.assertFalse(self.assistant.pilot.busy)

    def test_model_reply_without_json_does_nothing(self):
        self.assertEqual(read_action("sure thing"), {})

    def test_whatsapp_by_name_types_and_asks_before_sending(self):
        for phrase in ("open whatsapp and search Ravi and send I am late", "send I am late to Ravi on whatsapp"):
            with patch("mars.assistant.whatsapp.draft", return_value=(7, "Ravi")) as draft, \
                    patch("mars.assistant.desktop.interact", return_value="Done.") as interact:
                reply = self.assistant.handle(phrase, "voice")
                self.assertEqual(draft.call_args.args, ("Ravi", "I am late"), phrase)
                self.assertIn("yes or no", reply)
                interact.assert_not_called()
                self.assertEqual(self.assistant.handle("yes", "voice"), "Sent.")
                self.assertEqual(interact.call_args.args, (7, "keys", "{ENTER}"))


if __name__ == "__main__":
    unittest.main()
