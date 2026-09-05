"""Mock-only integration coverage for advanced voice, screen, and browser work."""

import unittest
from unittest.mock import patch

from mars.browser import BrowserLimits, BrowserService, MockBrowserProvider
from mars.browser.tools import register_browser_tools
from mars.core.agent import MARSAgent
from mars.llm.mock import MockLLMProvider
from mars.tools.base import ToolStatus
from mars.tools.builtin import create_default_registry
from mars.vision import ImageFrame, MockVisionProvider, VisionPermission, VisionService
from mars.vision.service import VisionLimits
from mars.voice import AudioChunk, MockSpeechToText, MockTextToSpeech, SimpleWakeWordDetector, VoicePipeline, VoicePipelineError


class TwoCaptureMic:
    def __init__(self): self.items = [AudioChunk(b"hey mars"), AudioChunk(b"command")]; self.stopped = False
    def start(self): pass
    def stop(self): self.stopped = True
    def capture(self, _timeout): return self.items.pop(0)


class Phase23VoiceTests(unittest.TestCase):
    def test_attended_wake_word_runs_the_same_callback_without_audio_history(self):
        mic = TwoCaptureMic(); tts = MockTextToSpeech()
        pipeline = VoicePipeline(mic, MockSpeechToText("open Chrome"), tts, SimpleWakeWordDetector(), lambda text: f"core:{text}", enabled=True)
        self.assertEqual(pipeline.wake_word_push_to_talk(), "core:open Chrome")
        self.assertTrue(mic.stopped); self.assertEqual(tts.spoken, ["core:open Chrome"])
        self.assertFalse(hasattr(pipeline, "audio_history"))
    def test_wake_word_never_activates_disabled_microphone(self):
        with self.assertRaises(VoicePipelineError):
            VoicePipeline(TwoCaptureMic(), MockSpeechToText(), MockTextToSpeech(), SimpleWakeWordDetector(), lambda text: text).wake_word_push_to_talk()


class Phase24ScreenTests(unittest.TestCase):
    def test_response_limits_rate_limits_and_active_window_context(self):
        frame = ImageFrame(b"screen", "png", 10, 10)
        service = VisionService(MockVisionProvider("screen summary"), permission=VisionPermission.ALLOWED, active_window=lambda: {"title": "MARS"}, limits=VisionLimits(max_requests=1))
        result = service.analyze_frame(frame)
        self.assertEqual(result.metadata["active_window"], {"title": "MARS"})
        self.assertFalse(service.analyze_frame(frame).success)
        too_long = VisionService(MockVisionProvider("x" * 20), permission=VisionPermission.ALLOWED, limits=VisionLimits(max_response_characters=5))
        self.assertFalse(too_long.analyze_frame(frame).success)


class Phase25BrowserTests(unittest.TestCase):
    def test_title_url_close_timeout_and_confirmation_boundary(self):
        provider = MockBrowserProvider(); service = BrowserService(provider, BrowserLimits(max_operation_seconds=0.1))
        service.open("https://example.test")
        registry = create_default_registry(); register_browser_tools(registry, service)
        agent = MARSAgent(MockLLMProvider(), registry)
        self.assertEqual(agent.execute_tool("page_title", {}).output["title"], "Example")
        self.assertEqual(agent.execute_tool("current_browser_url", {}).output["url"], "https://example.test")
        self.assertEqual(agent.execute_tool("close_browser_session", {}).status, ToolStatus.CONFIRMATION_REQUIRED)
        self.assertTrue(agent.execute_tool("close_browser_session", {}, confirmation_approved=True).success)
        with patch("mars.browser.service.monotonic", side_effect=(0.0, 1.0)):
            with self.assertRaises(Exception): BrowserService(MockBrowserProvider(), BrowserLimits(max_operation_seconds=0.1)).open("https://example.test")


if __name__ == "__main__": unittest.main()
