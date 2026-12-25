"""Offline regression coverage for local-first providers and local voice adapters."""

import json
import unittest
from unittest.mock import patch
from urllib.error import URLError

from mars.config import Settings
from mars.llm.factory import create_local_llm_provider, create_openai_llm_provider
from mars.llm.manager import ProviderManager, ProviderState
from mars.llm.mock import MockLLMProvider
from mars.llm.provider import LLMConfigurationError, LLMConnectionError
from mars.models import ChatRequest, Message, Role
from mars.voice.interfaces import AudioChunk, MockSpeechToText, MockTextToSpeech
from mars.voice.local import FasterWhisperSpeechToText, LocalVoiceError, SoundDeviceMicrophone, WindowsLocalTextToSpeech
from mars.voice.pipeline import VoicePipeline
from mars.voice.interfaces import SimpleWakeWordDetector


class FakeResponse:
    def __init__(self, payload: object) -> None:
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self):
        return self.payload


class Phase17Tests(unittest.TestCase):
    def request(self) -> ChatRequest:
        return ChatRequest(messages=(Message(Role.USER, "hello"),))

    def test_local_is_default_and_openai_is_never_automatic(self) -> None:
        settings = Settings(local_model="local-model")
        manager = ProviderManager(settings)
        self.assertEqual(manager.state, ProviderState.LOCAL)
        self.assertEqual(manager.status()["openai"], "disconnected")
        self.assertEqual(manager.get_active_provider().name, "local")

    def test_local_request_and_safe_error_mapping(self) -> None:
        provider = create_local_llm_provider(Settings(local_model="local-model"))
        payload = {"model": "local-model", "choices": [{"message": {"content": "local reply"}}]}
        with patch("mars.llm.openai_compatible.urlopen", return_value=FakeResponse(payload)):
            self.assertEqual(provider.generate(self.request()).message.content, "local reply")
        with patch("mars.llm.openai_compatible.urlopen", side_effect=URLError("offline")):
            with self.assertRaises(LLMConnectionError):
                provider.generate(self.request())

    def test_qwen_ollama_configuration_uses_the_local_openai_endpoint(self) -> None:
        provider = create_local_llm_provider(Settings(local_model="qwen3.5:9b"))
        self.assertEqual(provider.model, "qwen3.5:9b")
        self.assertEqual(provider.base_url, "http://localhost:11434/v1")
        self.assertEqual(provider._endpoint(), "http://localhost:11434/v1/chat/completions")

    def test_local_model_and_openai_credentials_are_validated(self) -> None:
        with self.assertRaises(LLMConfigurationError):
            create_local_llm_provider(Settings())
        with self.assertRaises(LLMConfigurationError) as raised:
            create_openai_llm_provider(Settings(openai_base_url="https://api.openai.com/v1", openai_model="gpt-test"))
        self.assertNotIn("None", str(raised.exception))

    def test_openai_switch_is_explicit_and_disconnect_returns_local(self) -> None:
        local = MockLLMProvider()
        openai = MockLLMProvider()
        manager = ProviderManager(
            Settings(local_model="local"),
            local_factory=lambda _settings: local,
            openai_factory=lambda _settings: openai,
        )
        self.assertIs(manager.get_active_provider(), local)
        self.assertIs(manager.connect_openai(), openai)
        self.assertEqual(manager.state, ProviderState.OPENAI)
        manager.disconnect_openai()
        self.assertEqual(manager.state, ProviderState.LOCAL)
        self.assertIs(manager.get_active_provider(), local)

    def test_owner_commands_are_centralized_and_keys_are_not_in_status(self) -> None:
        key = "private-config-value"
        manager = ProviderManager(
            Settings(local_model="local", openai_api_key=key),
            openai_factory=lambda _settings: MockLLMProvider(),
        )
        self.assertTrue(manager.handle_owner_command("Hey MARS, connect to OpenAI"))
        self.assertEqual(manager.state, ProviderState.OPENAI)
        self.assertTrue(manager.handle_owner_command("MARS, disconnect from OpenAI"))
        self.assertEqual(manager.state, ProviderState.LOCAL)
        self.assertFalse(manager.handle_owner_command("please use a different provider"))
        self.assertNotIn(key, str(manager.status()))


class FakeSoundDevice:
    def __init__(self) -> None:
        self.checked = False

    def check_input_settings(self, **_kwargs) -> None:
        self.checked = True

    def rec(self, frames: int, **_kwargs):
        return type("Audio", (), {"tobytes": lambda _self: b"\x00\x00" * frames})()


class FakeVoice:
    id = "voice-id"
    name = "Voice"


class FakeEngine:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    def getProperty(self, name): return [FakeVoice()] if name == "voices" else None
    def setProperty(self, _name, _value): return None
    def say(self, text): self.spoken.append(text)
    def runAndWait(self): return None


class Phase18Tests(unittest.TestCase):
    def test_microphone_is_explicit_bounded_and_has_no_history(self) -> None:
        backend = FakeSoundDevice()
        microphone = SoundDeviceMicrophone(sample_rate=10, max_duration=2, max_audio_bytes=40)
        with self.assertRaises(LocalVoiceError):
            microphone.capture(1)
        with patch("mars.voice.local.import_module", return_value=backend):
            microphone.start()
            audio = microphone.capture(99)
        self.assertTrue(backend.checked)
        self.assertEqual(len(audio.data), 40)
        microphone.stop()
        self.assertFalse(hasattr(microphone, "audio_history"))

    def test_microphone_missing_dependency_is_safe(self) -> None:
        microphone = SoundDeviceMicrophone()
        with patch("mars.voice.local.import_module", side_effect=ImportError):
            with self.assertRaises(LocalVoiceError):
                microphone.start()

    def test_local_stt_and_tts_use_in_memory_fakes(self) -> None:
        segment = type("Segment", (), {"text": "hello local"})()
        model = type("Model", (), {"transcribe": lambda _self, _audio, **_kwargs: ([segment], object())})()
        whisper = type("Whisper", (), {"WhisperModel": lambda *_args, **_kwargs: model})()
        stt = FasterWhisperSpeechToText("tiny")
        with patch("mars.voice.local.import_module", return_value=whisper):
            self.assertEqual(stt.transcribe(AudioChunk(b"\x00\x00" * 20)), "hello local")

        engine = FakeEngine()
        tts = WindowsLocalTextToSpeech("Voice", prefer_native=False)
        pyttsx3 = type("TTS", (), {"init": staticmethod(lambda **_kwargs: engine)})()
        with patch("mars.voice.local.import_module", return_value=pyttsx3):
            tts.speak("local reply")
        self.assertEqual(engine.spoken, ["local reply"])

    def test_native_sapi_path_uses_synchronous_speak_with_normal_volume_and_rate(self) -> None:
        native = type("Native", (), {
            "Voice": type("Voice", (), {"Name": "MARS Test Voice"})(),
            "Volume": 100, "Rate": 0,
            "Speak": lambda self, text: setattr(self, "spoken", text),
        })()
        tts = WindowsLocalTextToSpeech()
        with patch.object(tts, "_get_native_engine", return_value=native):
            tts.speak("real local reply")
            diagnostic = tts.diagnostic()
        self.assertEqual(native.spoken, "real local reply")
        self.assertEqual(tts._backend, "windows_sapi_system_speech")
        self.assertEqual(diagnostic["selected_backend"], "windows_sapi_system_speech")

    def test_pipeline_still_uses_attended_callback_and_mock_providers(self) -> None:
        microphone = type("Mic", (), {
            "start": lambda _self: None,
            "stop": lambda _self: None,
            "capture": lambda _self, _timeout: AudioChunk(b"audio"),
        })()
        tts = MockTextToSpeech()
        pipeline = VoicePipeline(
            microphone, MockSpeechToText("request"), tts, SimpleWakeWordDetector(), lambda text: f"handled {text}", enabled=True
        )
        self.assertEqual(pipeline.push_to_talk(), "handled request")
        self.assertEqual(tts.spoken, ["handled request"])


if __name__ == "__main__":
    unittest.main()
