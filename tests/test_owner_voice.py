import math
import os
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest
import base64
from unittest.mock import patch

from mars.cli import run_voice_command
from mars.config import Settings
from mars.voice import AudioChunk, HandsFreeState, HandsFreeVoiceService, LocalAcousticSpeakerVerifier, MockSpeechToText, MockTextToSpeech, SimpleWakeWordDetector, VoicePipeline
from mars.voice.startup import disable_startup, enable_startup, startup_launcher_path


def sample(frequency: float) -> AudioChunk:
    values = [int(12000 * math.sin(2 * math.pi * frequency * index / 16000)) for index in range(6400)]
    return AudioChunk(b"".join(value.to_bytes(2, "little", signed=True) for value in values))


class OwnerVoiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.path = Path(self.temp.name) / "owner.json"
        self.verifier = LocalAcousticSpeakerVerifier(self.path, threshold=0.995)
    def tearDown(self): self.temp.cleanup()

    def test_enrollment_verification_and_profile_deletion_store_no_audio(self):
        with self.assertRaises(ValueError): self.verifier.enroll_owner_voice([sample(120)])
        self.verifier.enroll_owner_voice([sample(120), sample(121), sample(119)])
        self.assertTrue(self.verifier.is_enrolled())
        self.assertTrue(self.verifier.verify_speaker(sample(120)).verified)
        self.assertNotIn(sample(120).data[:20].hex(), self.path.read_text())
        self.verifier.clear_owner_voice(); self.assertFalse(self.verifier.is_enrolled())

    def test_other_voice_and_missing_profile_are_denied_before_command(self):
        self.assertFalse(self.verifier.verify_speaker(sample(120)).verified)
        self.verifier.enroll_owner_voice([sample(120), sample(121), sample(119)])
        mic = type("Mic", (), {"start": lambda self: None, "stop": lambda self: None, "capture": lambda self, timeout: sample(120)})()
        pipeline = VoicePipeline(mic, MockSpeechToText("command"), MockTextToSpeech(), SimpleWakeWordDetector("arise"), lambda text: text, enabled=True)
        service = HandsFreeVoiceService(pipeline, self.verifier, enabled=True)
        self.assertFalse(service.process_wake_sample(AudioChunk(b"ARISE")))
        self.assertEqual(service.state, HandsFreeState.READY)

    def test_verified_wake_requires_detector_and_owner_profile(self):
        self.verifier.enroll_owner_voice([sample(120), sample(121), sample(119)])
        mic = type("Mic", (), {"start": lambda self: None, "stop": lambda self: None, "capture": lambda self, timeout: sample(120)})()
        pipeline = VoicePipeline(mic, MockSpeechToText("command"), MockTextToSpeech(), SimpleWakeWordDetector("arise"), lambda text: text, enabled=True)
        service = HandsFreeVoiceService(pipeline, self.verifier, enabled=True)
        # Real enrollment profile is checked separately; detector first blocks
        # non-wake audio and no command is processed.
        self.assertFalse(service.process_wake_sample(sample(120)))

    def test_verified_wake_allows_command_only_after_real_profile_match(self):
        self.verifier.enroll_owner_voice([sample(120), sample(121), sample(119)])
        mic = type("Mic", (), {"start": lambda self: None, "stop": lambda self: None, "capture": lambda self, timeout: sample(120)})()
        # This detector models a successful local wake detection; authorization
        # still comes from the acoustic profile rather than a boolean setting.
        detector = type("Wake", (), {"detect": lambda self, audio: True})()
        pipeline = VoicePipeline(mic, MockSpeechToText("command"), MockTextToSpeech(), detector, lambda text: text, enabled=True)
        service = HandsFreeVoiceService(pipeline, self.verifier, enabled=True)
        self.assertTrue(service.process_wake_sample(sample(120)))
        self.assertEqual(service.state, HandsFreeState.PROCESSING)

    def test_active_session_accepts_multiple_commands_without_arise_and_can_sleep(self):
        self.verifier.enroll_owner_voice([sample(120), sample(121), sample(119)])
        tts = MockTextToSpeech()
        mic = type("Mic", (), {"start": lambda self: None, "stop": lambda self: None, "capture": lambda self, timeout: sample(120)})()
        detector = type("Wake", (), {"detect": lambda self, audio: True})()
        pipeline = VoicePipeline(mic, MockSpeechToText("command"), tts, detector, lambda text: f"done: {text}", enabled=True)
        service = HandsFreeVoiceService(pipeline, self.verifier, enabled=True)
        self.assertTrue(service.process_wake_sample(sample(120)))
        service.owner_verified = True
        service.state = HandsFreeState.ACTIVE_CONVERSATION
        self.assertEqual(service.process_active_command("open youtube"), "done: open youtube")
        self.assertEqual(service.state, HandsFreeState.ACTIVE_CONVERSATION)
        self.assertEqual(service.process_active_command("open calculator"), "done: open calculator")
        self.assertEqual(service.process_active_command("go to sleep"), "Standing by.")
        self.assertEqual(service.state, HandsFreeState.READY)
        self.assertFalse(service.owner_verified)

    def test_visible_per_user_startup_launcher_can_be_removed(self):
        executable = Path(self.temp.name) / "MARS.exe"; executable.touch()
        with patch.dict(os.environ, {"APPDATA": self.temp.name, "MARS_LOCAL_MODEL": "qwen3.5:9b", "MARS_LLM_TIMEOUT": "180", "MARS_OPENAI_API_KEY": "never-write-me"}):
            launcher = enable_startup(executable)
            self.assertEqual(launcher, startup_launcher_path())
            contents = launcher.read_text(encoding="ascii")
            decoded = base64.b64decode(contents.split("-EncodedCommand ", 1)[1].strip()).decode("utf-16-le")
            self.assertIn(str(executable), decoded)
            self.assertIn("--hands-free", decoded)
            self.assertNotIn("MARS_LOCAL_MODEL=", contents)
            self.assertNotIn("MARS_LLM_TIMEOUT=", contents)
            self.assertNotIn("never-write-me", contents)
            self.assertTrue(disable_startup())
            self.assertFalse(launcher.exists())

    def test_cli_enrollment_is_guided_validates_each_sample_and_keeps_no_raw_audio(self):
        microphone = type("Mic", (), {
            "starts": 0, "stops": 0,
            "start": lambda self: setattr(self, "starts", self.starts + 1),
            "stop": lambda self: setattr(self, "stops", self.stops + 1),
            "capture": lambda self, _seconds: [sample(120), sample(121), sample(119)].pop(0),
        })()
        # Keep samples on the fake microphone to avoid a closure that would
        # accidentally recreate the list for each capture.
        microphone.items = [sample(120), sample(121), sample(119)]
        microphone.capture = lambda _seconds: microphone.items.pop(0)
        pipeline = type("Pipeline", (), {"microphone": microphone, "enable": lambda self: None})()
        settings = Settings(voice_enabled=True, speech_timeout=1, speaker_profile_path=self.path)
        output = StringIO()
        with patch("mars.cli.create_voice_pipeline", return_value=pipeline), redirect_stdout(output):
            self.assertEqual(run_voice_command(object(), ["voice", "enroll"], settings), 0)
        text = output.getvalue()
        self.assertIn("Owner voice enrollment starting", text)
        self.assertIn("Sample 1/3", text)
        self.assertIn("Recording now", text)
        self.assertIn("Sample 3/3 accepted", text)
        self.assertIn("enrollment complete", text)
        self.assertEqual((microphone.starts, microphone.stops), (3, 3))
        self.assertTrue(self.verifier.is_enrolled())
        self.assertNotIn(sample(120).data[:20].hex(), self.path.read_text())

    def test_cli_enrollment_rejects_silence_without_creating_profile(self):
        microphone = type("Mic", (), {
            "start": lambda self: None, "stop": lambda self: None,
            "capture": lambda self, _seconds: AudioChunk(b"\x00\x00" * 6400),
        })()
        pipeline = type("Pipeline", (), {"microphone": microphone, "enable": lambda self: None})()
        settings = Settings(voice_enabled=True, speech_timeout=1, speaker_profile_path=self.path)
        output, errors = StringIO(), StringIO()
        with patch("mars.cli.create_voice_pipeline", return_value=pipeline), redirect_stdout(output), redirect_stderr(errors):
            self.assertEqual(run_voice_command(object(), ["voice", "enroll"], settings), 2)
        self.assertIn("Sample 1/3 rejected", output.getvalue())
        self.assertIn("No speech-like variation", errors.getvalue())
        self.assertFalse(self.path.exists())


if __name__ == "__main__": unittest.main()
