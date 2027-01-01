"""Construction helpers for local voice components and test-compatible mocks."""

from typing import Callable

from mars.config import Settings
from mars.voice.interfaces import MockSpeechToText, MockTextToSpeech, SimpleWakeWordDetector, TranscriptionWakeWordDetector
from mars.voice.local import FasterWhisperSpeechToText, PiperTextToSpeech, SoundDeviceMicrophone
from mars.voice.personas import PersonaVoice
from mars.voice.pipeline import VoicePipeline
from mars.voice.spotter import SpottedWakeWordDetector


def _wake_detector(wake_word: str, stt):
    detector = TranscriptionWakeWordDetector(wake_word, stt)
    return SpottedWakeWordDetector(detector) if wake_word.casefold() == "arise" else detector


def create_voice_pipeline(settings: Settings, on_text: Callable[[str], str]) -> VoicePipeline:
    if settings.stt_provider == "mock_stt":
        stt = MockSpeechToText()
    elif settings.stt_provider == "local":
        stt = FasterWhisperSpeechToText(settings.stt_model, max_audio_bytes=settings.max_voice_audio_bytes, language=settings.voice_language, allow_model_download=settings.stt_allow_model_download)
    else:
        raise ValueError(f"Unsupported STT provider: {settings.stt_provider}")

    if settings.tts_provider == "mock_tts":
        tts = MockTextToSpeech()
    elif settings.tts_provider == "local":
        tts = PersonaVoice(settings.tts_voice)
    elif settings.tts_provider == "piper":
        tts = PiperTextToSpeech()
    else:
        raise ValueError(f"Unsupported TTS provider: {settings.tts_provider}")

    return VoicePipeline(
        SoundDeviceMicrophone(
            max_duration=settings.max_voice_recording_seconds,
            max_audio_bytes=settings.max_voice_audio_bytes,
            device=settings.voice_microphone_device,
        ),
        stt,
        tts,
        _wake_detector(settings.wake_word, stt) if settings.hands_free_enabled else SimpleWakeWordDetector(settings.wake_word),
        on_text,
        enabled=settings.voice_enabled,
        speech_timeout=min(settings.speech_timeout, settings.max_voice_recording_seconds),
        silence_timeout=settings.voice_silence_timeout,
    )
