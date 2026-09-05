"""Explicit, replaceable voice and wake-word architecture."""

from mars.voice.interfaces import (
    AudioChunk,
    MicrophoneState,
    MockSpeechToText,
    MockTextToSpeech,
    SimpleWakeWordDetector,
    SpeechToTextProvider,
    TextToSpeechProvider,
    VoiceInput,
    WakeWordDetector,
)
from mars.voice.pipeline import VoicePipeline, VoicePipelineError
from mars.voice.factory import create_voice_pipeline
from mars.voice.local import FasterWhisperSpeechToText, LocalVoiceError, SoundDeviceMicrophone, WindowsLocalTextToSpeech

__all__ = [
    "AudioChunk", "MicrophoneState", "MockSpeechToText", "MockTextToSpeech",
    "SpeechToTextProvider", "TextToSpeechProvider", "VoiceInput", "SimpleWakeWordDetector",
    "VoicePipeline", "VoicePipelineError", "WakeWordDetector",
    "create_voice_pipeline", "FasterWhisperSpeechToText", "LocalVoiceError",
    "SoundDeviceMicrophone", "WindowsLocalTextToSpeech",
]
