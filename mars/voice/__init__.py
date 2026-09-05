"""Explicit, replaceable voice and wake-word architecture."""

from mars.voice.interfaces import (
    AudioChunk,
    MicrophoneState,
    MockSpeechToText,
    MockTextToSpeech,
    SpeechToTextProvider,
    TextToSpeechProvider,
    VoiceInput,
    WakeWordDetector,
)
from mars.voice.pipeline import VoicePipeline, VoicePipelineError

__all__ = [
    "AudioChunk", "MicrophoneState", "MockSpeechToText", "MockTextToSpeech",
    "SpeechToTextProvider", "TextToSpeechProvider", "VoiceInput",
    "VoicePipeline", "VoicePipelineError", "WakeWordDetector",
]
