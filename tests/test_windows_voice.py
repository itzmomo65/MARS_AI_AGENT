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


class FailingMic(FakeMic):
    def start(self): raise RuntimeError("Windows input device denied access")


class FailingStt:
    name = "failing_stt"
    def transcribe(self, audio): raise RuntimeError("model could not decode bounded audio")


class FailingTts:
    name = "failing_tts"
    def speak(self, text): raise RuntimeError("Windows speaker backend unavailable")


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

    def test_successful_voice_pipeline_exposes_transcription_and_response(self):
        mic, tts = FakeMic(AudioChunk(b"bounded pcm")), MockTextToSpeech()
        pipeline = VoicePipeline(mic, MockSpeechToText("open notes"), tts, SimpleWakeWordDetector(), lambda text: f"done: {text}", enabled=True)
        self.assertEqual(pipeline.push_to_talk(), "done: open notes")
        self.assertEqual(pipeline.last_transcription, "open notes")
        self.assertEqual(tts.spoken, ["done: open notes"])
        self.assertTrue(mic.stopped)

    def test_voice_audio_diagnostics_are_bounded_and_do_not_retain_audio(self):
        audio = AudioChunk((1000).to_bytes(2, "little", signed=True) * 160)
        pipeline = VoicePipeline(FakeMic(audio), MockSpeechToText("hello"), MockTextToSpeech(), SimpleWakeWordDetector(), lambda text: text, enabled=True)
        pipeline.push_to_talk()
        self.assertEqual(pipeline.last_audio_diagnostics["sample_rate"], 16_000)
        self.assertEqual(pipeline.last_audio_diagnostics["channels"], 1)
        self.assertGreater(pipeline.last_audio_diagnostics["peak"], 0)
        self.assertEqual(pipeline.last_audio_diagnostics["vad_decision"], "speech_candidate")
        self.assertNotIn("data", pipeline.last_audio_diagnostics)

    def test_voice_errors_identify_the_failed_stage(self):
        audio = AudioChunk(b"bounded pcm")
        cases = [
            (VoicePipeline(FailingMic(audio), MockSpeechToText("text"), MockTextToSpeech(), SimpleWakeWordDetector(), lambda text: text, enabled=True), "Microphone stream could not be opened: Windows input device denied access"),
            (VoicePipeline(FakeMic(audio), FailingStt(), MockTextToSpeech(), SimpleWakeWordDetector(), lambda text: text, enabled=True), "Speech transcription failed: model could not decode bounded audio"),
            (VoicePipeline(FakeMic(audio), MockSpeechToText("text"), MockTextToSpeech(), SimpleWakeWordDetector(), lambda text: (_ for _ in ()).throw(RuntimeError("local model unavailable")), enabled=True), "Local model response failed: local model unavailable"),
            (VoicePipeline(FakeMic(audio), MockSpeechToText("text"), FailingTts(), SimpleWakeWordDetector(), lambda text: text, enabled=True), "Text-to-speech playback failed: Windows speaker backend unavailable"),
        ]
        for pipeline, expected in cases:
            with self.subTest(expected=expected), self.assertRaisesRegex(VoicePipelineError, expected):
                pipeline.push_to_talk()

    def test_no_speech_has_a_recoverable_actionable_error(self):
        pipeline = VoicePipeline(FakeMic(AudioChunk(b"bounded pcm")), MockSpeechToText(""), MockTextToSpeech(), SimpleWakeWordDetector(), lambda text: text, enabled=True)
        with self.assertRaisesRegex(VoicePipelineError, "Speak while the recording indicator is active"):
            pipeline.push_to_talk()
        # A subsequent attended push-to-talk invocation remains possible.
        pipeline.stt = MockSpeechToText("retry")
        self.assertEqual(pipeline.push_to_talk(), "retry")


if __name__ == "__main__": unittest.main()
