"""Explicit, replaceable voice and wake-word architecture."""

from mars.voice.interfaces import (
    AudioChunk,
    MicrophoneState,
    MockSpeechToText,
    MockTextToSpeech,
    SimpleWakeWordDetector,
    TranscriptionWakeWordDetector,
    SpeechToTextProvider,
    TextToSpeechProvider,
    VoiceInput,
    WakeWordDetector,
)
from mars.voice.pipeline import VoicePipeline, VoicePipelineError
from mars.voice.factory import create_voice_pipeline
from mars.voice.local import FasterWhisperSpeechToText, LocalVoiceError, SoundDeviceMicrophone, WindowsLocalTextToSpeech
from mars.voice.speaker import EcapaSpeakerVerifier, LocalAcousticSpeakerVerifier, SpeakerVerification, SpeakerVerifier, create_speaker_verifier
from mars.voice.handsfree import HandsFreeState, HandsFreeVoiceService

__all__ = [
    "AudioChunk", "MicrophoneState", "MockSpeechToText", "MockTextToSpeech",
    "SpeechToTextProvider", "TextToSpeechProvider", "VoiceInput", "SimpleWakeWordDetector", "TranscriptionWakeWordDetector",
    "VoicePipeline", "VoicePipelineError", "WakeWordDetector",
    "create_voice_pipeline", "FasterWhisperSpeechToText", "LocalVoiceError",
    "SoundDeviceMicrophone", "WindowsLocalTextToSpeech",
    "HandsFreeState", "HandsFreeVoiceService", "LocalAcousticSpeakerVerifier", "EcapaSpeakerVerifier", "create_speaker_verifier", "SpeakerVerification", "SpeakerVerifier",
]
