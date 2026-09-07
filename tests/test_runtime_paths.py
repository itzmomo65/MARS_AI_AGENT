"""Regression coverage for writable MARS persistence in frozen Windows runs."""

import math
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mars.config import Settings
from mars.desktop.application import create_application
from mars.paths import application_data_dir, configured_data_dir
from mars.voice import AudioChunk, LocalAcousticSpeakerVerifier


def voice_sample(frequency: float) -> AudioChunk:
    values = [int(12000 * math.sin(2 * math.pi * frequency * index / 16000)) for index in range(6400)]
    return AudioChunk(b"".join(value.to_bytes(2, "little", signed=True) for value in values))


class RuntimeDataPathTests(unittest.TestCase):
    def test_development_mode_keeps_the_existing_relative_data_default(self):
        with patch("mars.paths.is_packaged_runtime", return_value=False):
            self.assertEqual(application_data_dir(), Path("data"))
            self.assertEqual(configured_data_dir("test-data"), Path("test-data"))

    def test_frozen_windows_run_from_system32_uses_local_appdata(self):
        system32 = Path(os.environ.get("WINDIR", r"C:\\Windows")) / "System32"
        if not system32.is_dir():
            self.skipTest("Windows System32 is not available on this platform")
        original_cwd = Path.cwd()
        with tempfile.TemporaryDirectory() as local_app_data, patch.dict(os.environ, {"LOCALAPPDATA": local_app_data}, clear=True), patch("mars.paths.is_packaged_runtime", return_value=True):
            try:
                os.chdir(system32)
                settings = Settings.from_environment()
                expected = Path(local_app_data) / "MARS" / "data"
                self.assertEqual(settings.data_dir, expected)
                self.assertEqual(settings.allowed_roots, (expected,))
                self.assertEqual(settings.speaker_profile_path, expected / "owner_voice_profile.json")
                self.assertNotEqual(settings.data_dir, system32 / "data")

                # This constructs the filesystem sandbox plus SQLite memory,
                # task/workflow, and scheduler persistence from System32 CWD.
                application = create_application(settings)
                self.assertIsNotNone(application)
                self.assertTrue((expected / "mars.db").is_file())
                self.assertTrue((expected / "tasks.db").is_file())
                self.assertFalse((system32 / "data").exists())

                # The only persisted biometric artifact is the existing
                # derived profile format; raw PCM must never be written.
                raw = voice_sample(120)
                verifier = LocalAcousticSpeakerVerifier(settings.speaker_profile_path, threshold=0.995)
                verifier.enroll_owner_voice([raw, voice_sample(121), voice_sample(119)])
                profile = (expected / "owner_voice_profile.json").read_text(encoding="utf-8")
                self.assertTrue(verifier.is_enrolled())
                self.assertNotIn(raw.data[:32].hex(), profile)
            finally:
                os.chdir(original_cwd)

    def test_frozen_relative_override_is_anchored_below_user_data_not_cwd(self):
        with tempfile.TemporaryDirectory() as local_app_data, patch.dict(os.environ, {"LOCALAPPDATA": local_app_data}, clear=True), patch("mars.paths.is_packaged_runtime", return_value=True):
            self.assertEqual(configured_data_dir("portable"), Path(local_app_data) / "MARS" / "portable")

    def test_frozen_runtime_configuration_is_non_secret_persistent_and_environment_overridable(self):
        with tempfile.TemporaryDirectory() as local_app_data, patch.dict(os.environ, {"LOCALAPPDATA": local_app_data}, clear=True), patch("mars.paths.is_packaged_runtime", return_value=True):
            settings = Settings.from_environment()
            config = Path(local_app_data) / "MARS" / "settings.json"
            self.assertEqual(settings.local_model, "qwen3.5:9b")
            self.assertEqual(settings.local_base_url, "http://localhost:11434/v1")
            self.assertEqual(settings.llm_timeout, 180.0)
            self.assertTrue(settings.voice_enabled)
            self.assertTrue(settings.hands_free_enabled)
            saved = json.loads(config.read_text(encoding="utf-8"))
            self.assertEqual(saved["local_model"], "qwen3.5:9b")
            self.assertFalse(any("key" in name.lower() or "token" in name.lower() for name in saved))
            config.write_text(json.dumps({"local_model": "custom-local", "voice_microphone_device": 3}), encoding="utf-8")
            overridden = Settings.from_environment()
            self.assertEqual(overridden.local_model, "custom-local")
            self.assertEqual(overridden.voice_microphone_device, 3)
            with patch.dict(os.environ, {"MARS_LOCAL_MODEL": "environment-wins"}, clear=False):
                self.assertEqual(Settings.from_environment().local_model, "environment-wins")


if __name__ == "__main__":
    unittest.main()
