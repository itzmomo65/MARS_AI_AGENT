"""Provider-independent voice interfaces and deterministic mocks."""

from dataclasses import dataclass
from enum import StrEnum
import re
import struct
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


# Ways the speech model commonly writes a spoken "ARISE".
_ARISE = re.compile(r"\b(a ?r+i[sz]e[ds]?|a rice|arrives? mars|rise,? mars|a raise|erise|ar[iy]s,? mars)\b")


def matches_wake_word(wake_word: str, text: str) -> bool:
    heard = " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())
    if wake_word == "arise":
        return bool(_ARISE.search(heard))
    return wake_word in heard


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
    def __init__(self, wake_word: str, stt: SpeechToTextProvider, *, min_rms: float = 80.0) -> None:
        if not wake_word.strip():
            raise ValueError("wake_word cannot be empty")
        self.wake_word, self.stt = wake_word.casefold(), stt
        if min_rms < 0:
            raise ValueError("min_rms cannot be negative")
        self.min_rms = min_rms
        self.last_transcription = ""

    def detect(self, audio: AudioChunk) -> bool:
        # Wake windows are short PCM16 mono buffers. Avoid invoking Whisper
        # for silence/noise-only windows; this keeps the listener responsive
        # without changing wake-word or owner-verification decisions.
        if len(audio.data) < 2:
            self.last_transcription = ""
            return False
        samples = struct.unpack("<%dh" % (len(audio.data) // 2), audio.data[: len(audio.data) - len(audio.data) % 2])
        rms = (sum(sample * sample for sample in samples) / len(samples)) ** 0.5
        if rms < self.min_rms:
            self.last_transcription = ""
            return False
        fast = getattr(self.stt, "transcribe_fast", None)
        text = fast(audio) if callable(fast) else self.stt.transcribe(audio)
        self.last_transcription = text.strip()
        return matches_wake_word(self.wake_word, self.last_transcription)
