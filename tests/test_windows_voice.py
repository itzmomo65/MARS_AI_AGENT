from pathlib import Path
import tempfile
import unittest

from mars.computer import ComputerInteraction, ComputerInteractionError, UIElement
from mars.tools.base import ToolStatus
from mars.tools.builtin import create_default_registry
from mars.voice import AudioChunk, MicrophoneState, MockSpeechToText, MockTextToSpeech, VoicePipeline, VoicePipelineError
from mars.voice.interfaces import SimpleWakeWordDetector
from mars.voice.cli import voice_status
from mars.windows import WindowsAgent
from mars.windows.agent import WindowsCapabilityError, WindowsLimits
from mars.windows.tools import register_windows_tools


class FakeWindowsAdapter:
    def system_info(self): return {"os": "Windows", "release": "11", "version": "test", "secret": "excluded"}
    def processes(self, limit): return [{"pid": 1, "name": "safe"}][:limit]
    def process_info(self, process_id): return {"pid": process_id, "name": "safe"}
    def windows(self, limit): return [{"title": "MARS", "id": "window-1"}][:limit]
    def active_window(self): return {"title": "MARS", "id": "window-1"}
    def clipboard_text(self): return "clipboard"


class FakeUI:
    def __init__(self): self.element = UIElement("button-1", "Run", "button")
    def active_window(self): return {"title": "MARS"}
    def find_element(self, identifier): return self.element if identifier == self.element.identifier else None
    def invoke(self, element, action): return {"invoked": element.identifier, "action": action}
    def enter_text(self, element, text): return {"entered": len(text)}


class FakeScreen:
    def capture(self, max_bytes): return {"format": "png", "bytes": min(10, max_bytes), "ephemeral": True}


class FakeMic:
    def __init__(self, audio): self.audio = audio; self.started = False; self.stopped = False
    def start(self): self.started = True
    def stop(self): self.stopped = True
    def capture(self, timeout): return self.audio


class WindowsComputerVoiceTests(unittest.TestCase):
    def test_windows_capabilities_and_permissions(self):
        agent = WindowsAgent(FakeWindowsAdapter(), WindowsLimits(max_processes=1, max_windows=1, clipboard_enabled=False))
        registry = create_default_registry()
        register_windows_tools(registry, agent)
        self.assertEqual(registry.get("get_os_info").execute({}, None).status, ToolStatus.SUCCESS)
        with self.assertRaises(WindowsCapabilityError): agent.get_clipboard_text()
        self.assertEqual(registry.get("get_clipboard_text").permission_level.value, "safe")

    def test_computer_inspection_confirmation_and_limits(self):
        interaction = ComputerInteraction(FakeUI(), FakeScreen(), max_actions=1)
        self.assertEqual(interaction.active_window()["title"], "MARS")
        registry = create_default_registry()
        from mars.computer.tools import register_computer_tools
        register_computer_tools(registry, interaction)
        self.assertEqual(registry.get("invoke_ui_element").permission_level.value, "user_confirmation")
        self.assertEqual(interaction.invoke("button-1", "invoke")["invoked"], "button-1")
        with self.assertRaises(ComputerInteractionError): interaction.invoke("button-1", "invoke")
        self.assertTrue(interaction.screenshot(2)["ephemeral"])

    def test_voice_disabled_push_to_talk_wake_word_and_transient_tts(self):
        mic = FakeMic(AudioChunk(b"hello"))
        tts = MockTextToSpeech()
        pipeline = VoicePipeline(mic, MockSpeechToText("hello"), tts, SimpleWakeWordDetector(), lambda text: text.upper())
        self.assertEqual(pipeline.state, MicrophoneState.DISABLED)
        with self.assertRaises(VoicePipelineError): pipeline.push_to_talk()
        pipeline.enable()
        self.assertTrue(pipeline.listen_for_wake_word(AudioChunk(b"Hey MARS")))
        self.assertEqual(pipeline.push_to_talk(), "HELLO")
        self.assertEqual(tts.spoken, ["HELLO"])
        self.assertEqual(pipeline.state, MicrophoneState.READY)
        self.assertIn("Microphone: disabled", voice_status())

    def test_voice_does_not_store_audio(self):
        mic = FakeMic(AudioChunk(b"private audio"))
        pipeline = VoicePipeline(mic, MockSpeechToText("text"), MockTextToSpeech(), SimpleWakeWordDetector(), lambda text: "ok", enabled=True)
        pipeline.push_to_talk()
        self.assertFalse(hasattr(pipeline, "audio_history"))


if __name__ == "__main__": unittest.main()
