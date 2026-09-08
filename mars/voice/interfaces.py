"""Provider-independent voice interfaces and deterministic mocks."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class MicrophoneState(StrEnum):
    DISABLED = "disabled"
    READY = "ready"
    LISTENING = "listening"
    PROCESSING = "processing"
    ERROR = "error"


@dataclass(frozen=True)
class AudioChunk:
    data: bytes
    sample_rate: int = 16_000


class VoiceInput(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def capture(self, timeout: float) -> AudioChunk: ...


class SpeechToTextProvider(Protocol):
    name: str
    def transcribe(self, audio: AudioChunk) -> str: ...


class TextToSpeechProvider(Protocol):
    name: str
    def speak(self, text: str) -> None: ...


class WakeWordDetector(Protocol):
    wake_word: str
    def detect(self, audio: AudioChunk) -> bool: ...


class MockSpeechToText:
    name = "mock_stt"

    def __init__(self, text: str = "") -> None:
        self.text = text

    def transcribe(self, audio: AudioChunk) -> str:
        return self.text


class MockTextToSpeech:
    name = "mock_tts"

    def __init__(self) -> None:
        self.spoken: list[str] = []

    def speak(self, text: str) -> None:
        self.spoken.append(text)


class SimpleWakeWordDetector:
    def __init__(self, wake_word: str = "Hey MARS") -> None:
        if not wake_word.strip():
            raise ValueError("wake_word cannot be empty")
        self.wake_word = wake_word.casefold()

    def detect(self, audio: AudioChunk) -> bool:
        try:
            text = audio.data.decode("utf-8")
        except UnicodeDecodeError:
            return False
        return self.wake_word in text.casefold()


class TranscriptionWakeWordDetector:
    """Local-STT wake detector for actual microphone PCM; no audio is stored."""
    def __init__(self, wake_word: str, stt: SpeechToTextProvider) -> None:
        if not wake_word.strip():
            raise ValueError("wake_word cannot be empty")
        self.wake_word, self.stt = wake_word.casefold(), stt
        self.last_transcription = ""

    def detect(self, audio: AudioChunk) -> bool:
        fast = getattr(self.stt, "transcribe_fast", None)
        text = fast(audio) if callable(fast) else self.stt.transcribe(audio)
        self.last_transcription = text.strip()
        return self.wake_word in self.last_transcription.casefold()
