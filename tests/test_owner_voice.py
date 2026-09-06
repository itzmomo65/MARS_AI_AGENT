import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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

    def test_visible_per_user_startup_launcher_can_be_removed(self):
        executable = Path(self.temp.name) / "MARS.exe"; executable.touch()
        with patch.dict(os.environ, {"APPDATA": self.temp.name, "MARS_LOCAL_MODEL": "qwen3.5:9b", "MARS_LLM_TIMEOUT": "180", "MARS_OPENAI_API_KEY": "never-write-me"}):
            launcher = enable_startup(executable)
            self.assertEqual(launcher, startup_launcher_path())
            self.assertIn(f'"{executable}" --hands-free', launcher.read_text(encoding="utf-8"))
            self.assertIn('MARS_LOCAL_MODEL=qwen3.5:9b', launcher.read_text(encoding="utf-8"))
            self.assertIn('MARS_LLM_TIMEOUT=180', launcher.read_text(encoding="utf-8"))
            self.assertNotIn("never-write-me", launcher.read_text(encoding="utf-8"))
            self.assertTrue(disable_startup())
            self.assertFalse(launcher.exists())


if __name__ == "__main__": unittest.main()
