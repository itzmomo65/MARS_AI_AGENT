"""Optional, local-only adapters for microphone, STT, and TTS.

No optional package is imported until an owner explicitly constructs or uses
the relevant adapter.  These adapters never upload audio or use a network.
"""

from __future__ import annotations

from io import BytesIO
from importlib import import_module
import wave

from mars.voice.interfaces import AudioChunk


class LocalVoiceError(RuntimeError):
    """Safe error for missing local voice capabilities or device failures."""


def _failure_detail(error: Exception) -> str:
    """Return one bounded diagnostic line without including audio or secrets."""
    return (str(error).replace("\n", " ").strip() or error.__class__.__name__)[:240]


class SoundDeviceMicrophone:
    """Bounded push-to-talk microphone backed by the optional sounddevice API."""

    name = "sounddevice"

    def __init__(
        self, *, sample_rate: int = 16_000, max_duration: float = 30.0, max_audio_bytes: int = 10_000_000, device: str | int | None = None) -> None:
        if sample_rate <= 0 or max_duration <= 0 or max_audio_bytes <= 0:
            raise ValueError("microphone limits must be positive")
        self.sample_rate = sample_rate
        self.max_duration = max_duration
        self.max_audio_bytes = max_audio_bytes
        self.device = device
        self._started = False

    def _backend(self):
        try:
            return import_module("sounddevice")
        except ImportError as error:
            raise LocalVoiceError("Local microphone support requires the optional 'voice' extra") from error

    def start(self) -> None:
        # Checking the selected input before capture gives a useful, local error
        # without starting a background stream.
        try:
            self._backend().check_input_settings(device=self.device, samplerate=self.sample_rate, channels=1)
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Local microphone is unavailable: {_failure_detail(error)}") from error
        self._started = True

    def stop(self) -> None:
        self._started = False

    def capture(self, timeout: float) -> AudioChunk:
        if not self._started:
            raise LocalVoiceError("Microphone has not been started")
        if timeout <= 0:
            raise LocalVoiceError("Recording duration must be positive")
        duration = min(timeout, self.max_duration)
        frames = int(self.sample_rate * duration)
        if frames * 2 > self.max_audio_bytes:
            raise LocalVoiceError("Configured recording exceeds the audio size limit")
        try:
            backend = self._backend()
            recording = backend.rec(frames, device=self.device, samplerate=self.sample_rate, channels=1, dtype="int16", blocking=True)
            data = recording.tobytes()
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Local microphone recording failed: {_failure_detail(error)}") from error
        if not data or len(data) > self.max_audio_bytes:
            raise LocalVoiceError("Captured audio is invalid or exceeds the size limit")
        return AudioChunk(data=data, sample_rate=self.sample_rate)


class FasterWhisperSpeechToText:
    """Optional CPU-capable faster-whisper adapter using in-memory WAV audio."""

    name = "local_whisper"

    def __init__(self, model: str, *, max_audio_bytes: int = 10_000_000, language: str | None = None, allow_model_download: bool = False) -> None:
        if not model.strip():
            raise ValueError("STT model cannot be empty")
        self.model_name = model
        self.max_audio_bytes = max_audio_bytes
        self.language = language
        self.allow_model_download = allow_model_download
        self._model = None

    def _get_model(self):
        if self._model is None:
            try:
                whisper = import_module("faster_whisper")
                self._model = whisper.WhisperModel(
                    self.model_name, device="cpu", compute_type="int8",
                    local_files_only=not self.allow_model_download,
                )
            except ImportError as error:
                raise LocalVoiceError("Local STT requires the optional 'voice' extra") from error
            except Exception as error:
                raise LocalVoiceError(f"Local STT model is unavailable: {_failure_detail(error)}") from error
        return self._model

    @staticmethod
    def _wav(audio: AudioChunk) -> BytesIO:
        buffer = BytesIO()
        with wave.open(buffer, "wb") as output:
            output.setnchannels(1)
            output.setsampwidth(2)
            output.setframerate(audio.sample_rate)
            output.writeframes(audio.data)
        buffer.seek(0)
        return buffer

    def transcribe(self, audio: AudioChunk) -> str:
        if not audio.data or len(audio.data) > self.max_audio_bytes or audio.sample_rate <= 0:
            raise LocalVoiceError("Audio input is invalid or exceeds the size limit")
        try:
            options = {"vad_filter": True}
            if self.language:
                options["language"] = self.language
            segments, _info = self._get_model().transcribe(self._wav(audio), **options)
            return "".join(segment.text for segment in segments).strip()
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Local speech transcription failed: {_failure_detail(error)}") from error


class WindowsLocalTextToSpeech:
    """Windows-friendly pyttsx3 adapter; synthesis and playback stay local."""

    name = "local_tts"

    def __init__(self, voice: str = "default", *, max_characters: int = 4_000) -> None:
        if max_characters <= 0:
            raise ValueError("TTS text limit must be positive")
        self.voice = voice
        self.max_characters = max_characters
        self._engine = None

    def _get_engine(self):
        if self._engine is None:
            try:
                self._engine = import_module("pyttsx3").init()
            except ImportError as error:
                raise LocalVoiceError("Local TTS requires the optional 'voice' extra") from error
            except Exception as error:
                raise LocalVoiceError(f"Local TTS engine is unavailable: {_failure_detail(error)}") from error
            if self.voice != "default":
                voices = self._engine.getProperty("voices")
                selected = next((item for item in voices if self.voice in {getattr(item, "id", ""), getattr(item, "name", "")}), None)
                if selected is None:
                    raise LocalVoiceError("Configured local TTS voice is unavailable")
                self._engine.setProperty("voice", selected.id)
        return self._engine

    def speak(self, text: str) -> None:
        if not text.strip():
            return
        if len(text) > self.max_characters:
            raise LocalVoiceError("TTS text exceeds the configured size limit")
        try:
            engine = self._get_engine()
            engine.say(text)
            engine.runAndWait()
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Local TTS playback failed: {_failure_detail(error)}") from error
