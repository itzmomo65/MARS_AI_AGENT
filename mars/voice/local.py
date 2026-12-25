"""Optional, local-only adapters for microphone, STT, and TTS.

No optional package is imported until an owner explicitly constructs or uses
the relevant adapter.  These adapters never upload audio or use a network.
"""

from __future__ import annotations

from array import array
from collections import deque
from io import BytesIO
from importlib import import_module
import os
import sys
from pathlib import Path
import struct
import wave
import ctypes
from threading import Event
from typing import Any

from mars.voice.interfaces import AudioChunk
from mars.paths import application_data_dir


class LocalVoiceError(RuntimeError):
    """Safe error for missing local voice capabilities or device failures."""


def _failure_detail(error: Exception) -> str:
    """Return one bounded diagnostic line without including audio or secrets."""
    return (str(error).replace("\n", " ").strip() or error.__class__.__name__)[:240]


def _add_nvidia_dll_dirs() -> None:
    """Let Windows find the CUDA DLLs installed by the nvidia-* pip packages."""
    if sys.platform != "win32":
        return
    for entry in sys.path:
        for folder in Path(entry or ".").glob("nvidia/*/bin"):
            location = str(folder.resolve())
            if location in os.environ.get("PATH", "").split(os.pathsep):
                continue
            os.environ["PATH"] = location + os.pathsep + os.environ.get("PATH", "")
            os.add_dll_directory(location)


class SoundDeviceMicrophone:
    """Bounded push-to-talk microphone backed by the optional sounddevice API."""

    name = "sounddevice"

    def __init__(
        self, *, sample_rate: int = 16_000, max_duration: float = 30.0, max_audio_bytes: int = 10_000_000, device: str | int | None = None) -> None:
        if sample_rate <= 0 or max_duration <= 0 or max_audio_bytes <= 0:
            raise ValueError("microphone limits must be positive")
        self.sample_rate = sample_rate
        self.capture_sample_rate = sample_rate
        self.max_duration = max_duration
        self.max_audio_bytes = max_audio_bytes
        self.device = device
        self.selected_device_name: str | None = None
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
            backend = self._backend()
            # Windows often exposes a ``Microsoft Sound Mapper`` alias before
            # the real capture endpoint.  That alias can be silent for a
            # packaged process even though the physical microphone works.
            # Resolve a physical input endpoint once, without persisting audio
            # or changing the user's system default device.
            if self.device is None:
                self.device = self._physical_input_device(backend)
            query = getattr(backend, "query_devices", None)
            info = query(self.device, "input") if callable(query) else {}
            self.selected_device_name = str(info.get("name", ""))[:160] or None
            try:
                backend.check_input_settings(device=self.device, samplerate=self.capture_sample_rate, channels=1)
            except Exception as first_error:
                # Some Windows Realtek endpoints expose only their native
                # shared-mode rate (commonly 44.1/48 kHz).  PortAudio cannot
                # open those devices at 16 kHz, so negotiate the endpoint's
                # advertised rate and let Whisper consume that WAV directly.
                if not callable(query):
                    raise first_error
                native_rate = int(round(float(info.get("default_samplerate", 0))))
                if native_rate <= 0 or native_rate == self.capture_sample_rate:
                    raise first_error
                backend.check_input_settings(device=self.device, samplerate=native_rate, channels=1)
                self.capture_sample_rate = native_rate
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Local microphone is unavailable: {_failure_detail(error)}") from error
        self._started = True

    @staticmethod
    def _physical_input_device(backend):
        query = getattr(backend, "query_devices", None)
        if not callable(query):
            return None
        preferred = []
        try:
            devices = query()
        except Exception:
            return None
        # Respect the user's Windows default input endpoint when it is a
        # physical microphone. Virtual HAP/"HD Audio ... input" endpoints can
        # return a prefilled buffer and make enrollment appear to finish
        # instantly without recording the live voice.
        try:
            default = getattr(backend, "default", None)
            default_id = default.device[0] if default is not None else None
            if isinstance(default_id, int) and 0 <= default_id < len(devices):
                default_name = str(devices[default_id].get("name", ""))
                lowered = default_name.casefold()
                if devices[default_id].get("max_input_channels", 0) and not any(token in lowered for token in ("sound mapper", "stereo mix", "pc speaker", "primary sound", "mic array input")):
                    return default_id
        except Exception:
            pass
        for index, info in enumerate(devices):
            if int(info.get("max_input_channels", 0)) < 1:
                continue
            name = str(info.get("name", ""))
            lowered = name.casefold()
            if any(token in lowered for token in ("sound mapper", "stereo mix", "pc speaker", "primary sound")):
                continue
            score = 0
            if "microphone" in lowered or "mic" in lowered:
                score += 2
            if "array" in lowered:
                score += 1
            preferred.append((score, index))
        if preferred:
            return max(preferred)[1]
        return None

    def stop(self) -> None:
        self._started = False

    def capture_phrase(
        self,
        timeout: float,
        *,
        end_silence: float = 0.9,
        min_seconds: float = 0.0,
        on_partial=None,
        should_stop=None,
    ) -> AudioChunk | None:
        """Record one phrase and return as soon as the speaker pauses.

        Returns None when nobody spoke within ``timeout`` seconds.
        ``min_seconds`` keeps the clip at least that long by including audio
        from just before the speech started.
        """
        if not self._started:
            raise LocalVoiceError("Microphone has not been started")
        if timeout <= 0:
            raise LocalVoiceError("Recording duration must be positive")
        block_seconds = 0.1
        rate = self.capture_sample_rate
        frames = int(rate * block_seconds)
        limit = int(min(timeout, self.max_duration) / block_seconds)
        limit = min(limit, self.max_audio_bytes // (frames * 2))
        quiet_blocks = max(1, round(end_silence / block_seconds))
        minimum = round(min_seconds / block_seconds)
        floor_level = float(os.getenv("MARS_VOICE_MIN_LEVEL", "120"))
        before: deque = deque(maxlen=max(4, minimum))
        levels: deque = deque(maxlen=50)
        clip: list[bytes] = []
        voiced = quiet = waited = 0
        try:
            backend = self._backend()
            with backend.RawInputStream(samplerate=rate, blocksize=frames, device=self.device, channels=1, dtype="int16") as stream:
                while not (should_stop and should_stop()):
                    block, _overflowed = stream.read(frames)
                    block = bytes(block)
                    samples = array("h", block)
                    level = (sum(value * value for value in samples) / max(1, len(samples))) ** 0.5
                    levels.append(level)
                    # Adapt to the room: speech must stand clearly above the
                    # quietest recent block.
                    threshold = min(max(min(levels) * 2.5, floor_level), 1500.0)
                    loud = level >= threshold
                    if not clip:
                        before.append(block)
                        voiced = voiced + 1 if loud else 0
                        waited += 1
                        if voiced >= 2:
                            clip = list(before)[-4:]
                        elif waited >= limit:
                            return None
                        continue
                    clip.append(block)
                    quiet = 0 if loud else quiet + 1
                    if quiet >= quiet_blocks or len(clip) >= limit:
                        break
                    if on_partial and not quiet and len(clip) % 5 == 0:
                        on_partial(AudioChunk(data=b"".join(clip), sample_rate=rate))
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Local microphone recording failed: {_failure_detail(error)}") from error
        if not clip or (should_stop and should_stop()):
            return None
        if len(clip) < minimum:
            earlier = list(before)[:-4]
            clip = earlier[-(minimum - len(clip)):] + clip
        return AudioChunk(data=b"".join(clip), sample_rate=rate)

    def capture(self, timeout: float) -> AudioChunk:
        if not self._started:
            raise LocalVoiceError("Microphone has not been started")
        if timeout <= 0:
            raise LocalVoiceError("Recording duration must be positive")
        duration = min(timeout, self.max_duration)
        frames = int(self.capture_sample_rate * duration)
        if frames * 2 > self.max_audio_bytes:
            raise LocalVoiceError("Configured recording exceeds the audio size limit")
        try:
            backend = self._backend()
            recording = backend.rec(frames, device=self.device, samplerate=self.capture_sample_rate, channels=1, dtype="int16", blocking=True)
            data = recording.tobytes()
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Local microphone recording failed: {_failure_detail(error)}") from error
        if not data or len(data) > self.max_audio_bytes:
            raise LocalVoiceError("Captured audio is invalid or exceeds the size limit")
        return AudioChunk(data=data, sample_rate=self.capture_sample_rate)


class FasterWhisperSpeechToText:
    """Optional CPU-capable faster-whisper adapter using in-memory WAV audio."""

    name = "local_whisper"

    def __init__(self, model: str, *, max_audio_bytes: int = 10_000_000, language: str | None = None, allow_model_download: bool = False, device: str = "auto", compute_type: str = "auto") -> None:
        if not model.strip():
            raise ValueError("STT model cannot be empty")
        self.model_name = model
        self.max_audio_bytes = max_audio_bytes
        self.language = language
        self.allow_model_download = allow_model_download
        self.device = device.strip().lower()
        self.compute_type = compute_type.strip().lower()
        if self.device not in {"auto", "cpu", "cuda"}:
            raise ValueError("STT device must be auto, cpu, or cuda")
        if self.compute_type not in {"auto", "int8", "int8_float16", "float16", "float32"}:
            raise ValueError("Unsupported STT compute type")
        self._model = None
        self.runtime_device: str | None = None
        self.runtime_compute_type: str | None = None
        self.cuda_fallback_error: str | None = None

    @staticmethod
    def _cuda_available(ctranslate2: Any) -> bool:
        """Return true only when CTranslate2 and the NVIDIA driver are usable.

        CTranslate2 can be built with CUDA support even when the machine has no
        usable driver.  Checking both the supported compute types and the
        driver library prevents a packaged process from repeatedly attempting a
        CUDA load that will always fail.
        """
        try:
            _add_nvidia_dll_dirs()
            supported = ctranslate2.get_supported_compute_types("cuda")
            if not supported:
                return False
            if sys.platform == "win32":
                ctypes.WinDLL("nvcuda.dll")
                # CTranslate2's CUDA backend also needs the matching cuBLAS
                # and cuDNN runtime. A driver alone is insufficient, and a
                # frozen app must fall back to CPU when these DLLs are absent.
                ctypes.WinDLL("cublas64_12.dll")
                ctypes.WinDLL("cudnn64_9.dll")
            else:
                ctypes.CDLL("libcuda.so.1")
            return True
        except Exception:
            return False

    def _runtime_candidates(self, ctranslate2: Any) -> list[tuple[str, str]]:
        if self.device == "cpu":
            return [("cpu", "int8" if self.compute_type == "auto" else self.compute_type)]
        cuda = self._cuda_available(ctranslate2)
        if self.device == "cuda" and not cuda:
            raise LocalVoiceError("Configured STT CUDA runtime is unavailable")
        if cuda:
            supported = ctranslate2.get_supported_compute_types("cuda")
            compute = self.compute_type
            if compute == "auto":
                compute = "int8_float16" if "int8_float16" in supported else ("float16" if "float16" in supported else "int8")
            if compute in supported:
                return [("cuda", compute)]
            if self.device == "cuda":
                raise LocalVoiceError(f"STT CUDA compute type is unavailable: {compute}")
        # Auto mode always has a deterministic CPU fallback.
        return [("cpu", "int8" if self.compute_type == "auto" else self.compute_type)]

    def _get_model(self):
        if self._model is None:
            try:
                whisper = import_module("faster_whisper")
                ctranslate2 = import_module("ctranslate2")
                errors: list[str] = []
                for device, compute_type in self._runtime_candidates(ctranslate2):
                    try:
                        self._model = whisper.WhisperModel(
                            self.model_name, device=device, compute_type=compute_type,
                            local_files_only=not self.allow_model_download,
                        )
                        self.runtime_device = device
                        self.runtime_compute_type = compute_type
                        break
                    except Exception as error:
                        errors.append(f"{device}/{compute_type}: {_failure_detail(error)}")
                        if device == "cuda" and self.device == "auto":
                            self.cuda_fallback_error = _failure_detail(error)
                            # A driver can disappear between detection and model
                            # construction; continue with the safe CPU path.
                            continue
                        raise
                if self._model is None:
                    raise LocalVoiceError("; ".join(errors) or "STT model could not be loaded")
            except ImportError as error:
                raise LocalVoiceError("Local STT requires the optional 'voice' extra") from error
            except LocalVoiceError:
                raise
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
            options = {"vad_filter": True, "beam_size": 1, "best_of": 1, "temperature": 0.0, "condition_on_previous_text": False}
            if self.language:
                options["language"] = self.language
            segments, _info = self._get_model().transcribe(self._wav(audio), **options)
            return "".join(segment.text for segment in segments).strip()
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Local speech transcription failed: {_failure_detail(error)}") from error

    def transcribe_fast(self, audio: AudioChunk) -> str:
        """Low-latency bounded transcription used only for wake-word windows."""
        if not audio.data or len(audio.data) > self.max_audio_bytes or audio.sample_rate <= 0:
            raise LocalVoiceError("Audio input is invalid or exceeds the size limit")
        try:
            options = {"vad_filter": False, "beam_size": 1, "best_of": 1, "temperature": 0.0, "condition_on_previous_text": False, "without_timestamps": True}
            if self.language:
                options["language"] = self.language
            segments, _info = self._get_model().transcribe(self._wav(audio), **options)
            return "".join(segment.text for segment in segments).strip()
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Local wake-word transcription failed: {_failure_detail(error)}") from error


class WindowsLocalTextToSpeech:
    """Local Windows speech using native SAPI, with pyttsx3 as a fallback.

    pyttsx3's SAPI5 proxy can report a completed run loop in a frozen process
    without an audible utterance.  Prefer direct ``System.Speech`` SAPI calls,
    which synchronously own the utterance lifecycle.  Both paths remain local
    and satisfy the same TextToSpeechProvider abstraction.
    """

    name = "local_tts"

    def __init__(self, voice: str = "default", *, max_characters: int = 4_000, prefer_native: bool = True) -> None:
        if max_characters <= 0:
            raise ValueError("TTS text limit must be positive")
        self.voice = voice
        self.max_characters = max_characters
        self.prefer_native = prefer_native
        self._engine = None
        self._backend = "uninitialized"
        self._cancel = Event()

    @staticmethod
    def _system_speech_path() -> Path:
        framework = "Framework64" if struct.calcsize("P") * 8 == 64 else "Framework"
        return Path(os.getenv("WINDIR", r"C:\\Windows")) / "Microsoft.NET" / framework / "v4.0.30319" / "WPF" / "System.Speech.dll"

    def _get_native_engine(self):
        assembly = self._system_speech_path()
        if not assembly.is_file():
            raise LocalVoiceError("Windows System.Speech assembly is unavailable")
        try:
            pythonnet = import_module("pythonnet")
            try:
                pythonnet.load("netfx")
            except RuntimeError:
                # A host may already have loaded the compatible CLR runtime.
                pass
            clr = import_module("clr")
            clr.AddReference(str(assembly))
            synthesis = import_module("System.Speech.Synthesis")
            engine = synthesis.SpeechSynthesizer()
            engine.Volume = 100
            engine.Rate = 0
            if self.voice != "default":
                selected = next((item.VoiceInfo for item in engine.GetInstalledVoices() if self.voice in {item.VoiceInfo.Name, item.VoiceInfo.Id}), None)
                if selected is None:
                    engine.Dispose()
                    raise LocalVoiceError("Configured local TTS voice is unavailable")
                engine.SelectVoice(selected.Name)
            self._backend = "windows_sapi_system_speech"
            return engine
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Windows native SAPI engine is unavailable: {_failure_detail(error)}") from error

    def _get_engine(self):
        if self._engine is None:
            if self.prefer_native:
                try:
                    self._engine = self._get_native_engine()
                    self._backend = "windows_sapi_system_speech"
                    return self._engine
                except LocalVoiceError:
                    # Keep a local pyttsx3 fallback for machines lacking the
                    # legacy System.Speech assembly; diagnostics disclose it.
                    pass
            try:
                self._engine = import_module("pyttsx3").init(driverName="sapi5")
                self._backend = "pyttsx3_sapi5"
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

    def diagnostic(self) -> dict[str, Any]:
        """Return safe, non-audio diagnostics for the local TTS runtime."""
        report: dict[str, Any] = {
            "provider": self.name,
            "process_id": os.getpid(),
            "process_bitness": struct.calcsize("P") * 8,
            "working_directory": str(Path.cwd()),
            "configured_voice": self.voice,
            "native_sapi_assembly": str(self._system_speech_path()),
            "native_sapi_assembly_exists": self._system_speech_path().is_file(),
            "pyttsx3": {"available": False, "driver": "sapi5"},
            "native_sapi": {"available": False},
        }
        try:
            pyttsx3 = import_module("pyttsx3")
            fallback = pyttsx3.init(driverName="sapi5")
            report["pyttsx3"] = {
                "available": True, "driver": "sapi5", "engine": type(fallback).__name__,
                "voice_count": len(fallback.getProperty("voices") or []),
                "volume": fallback.getProperty("volume"), "rate": fallback.getProperty("rate"),
            }
            fallback.stop()
        except Exception as error:
            report["pyttsx3"] = {"available": False, "driver": "sapi5", "error": _failure_detail(error)}
        try:
            native = self._get_native_engine()
            report["native_sapi"] = {
                "available": True, "voice": native.Voice.Name,
                "volume": int(native.Volume), "rate": int(native.Rate),
            }
            native.Dispose()
        except Exception as error:
            report["native_sapi"] = {"available": False, "error": _failure_detail(error)}
        engine = self._get_engine()
        report["selected_backend"] = self._backend
        if self._backend == "windows_sapi_system_speech":
            report["selected_voice"] = engine.Voice.Name
            report["volume"] = int(engine.Volume)
            report["rate"] = int(engine.Rate)
        else:
            report["selected_voice"] = self.voice
            report["volume"] = engine.getProperty("volume")
            report["rate"] = engine.getProperty("rate")
        return report

    def stop(self) -> None:
        """Cut off the current sentence; safe to call from another thread."""
        self._cancel.set()

    def speak(self, text: str) -> None:
        if not text.strip():
            return
        if len(text) > self.max_characters:
            raise LocalVoiceError("TTS text exceeds the configured size limit")
        try:
            engine = self._get_engine()
            if self._backend == "windows_sapi_system_speech":
                # Synchronous native SAPI call: process lifetime cannot end
                # before the utterance has been submitted and completed.
                if not hasattr(engine, "SpeakAsync"):
                    engine.Speak(text)
                    return
                self._cancel.clear()
                prompt = engine.SpeakAsync(text)
                while not prompt.IsCompleted:
                    if self._cancel.wait(0.05):
                        engine.SpeakAsyncCancelAll()
                        break
            else:
                engine.say(text)
                engine.runAndWait()
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Local TTS playback failed: {_failure_detail(error)}") from error


class PiperTextToSpeech:
    """Offline neural Piper TTS with bounded, in-memory speaker playback."""

    name = "piper_tts"

    def __init__(self, model_path: str | Path | None = None, *, max_characters: int = 4_000, use_cuda: bool = False) -> None:
        if max_characters <= 0:
            raise ValueError("TTS text limit must be positive")
        model_name = "en_US-lessac-medium.onnx"
        default_model = application_data_dir().parent / "models" / "piper" / model_name
        appdata_model = Path(os.getenv("LOCALAPPDATA", "")) / "MARS" / "models" / "piper" / "en_US-lessac-medium.onnx"
        bundled_model = Path(getattr(sys, "_MEIPASS", "")) / "models" / "piper" / model_name
        self.model_path = Path(model_path) if model_path else next(
            (candidate for candidate in (default_model, appdata_model, bundled_model) if candidate.is_file()),
            default_model,
        )
        self.max_characters = max_characters
        self.use_cuda = use_cuda
        self._voice = None

    def _get_voice(self):
        if self._voice is None:
            if not self.model_path.is_file():
                raise LocalVoiceError(f"Piper voice model is unavailable: {self.model_path}")
            try:
                self._voice = import_module("piper").PiperVoice.load(str(self.model_path), use_cuda=self.use_cuda)
            except ImportError as error:
                raise LocalVoiceError("Piper TTS requires the optional neural voice package") from error
            except Exception as error:
                raise LocalVoiceError(f"Piper TTS model failed to load: {_failure_detail(error)}") from error
        return self._voice

    def speak(self, text: str) -> None:
        if not text.strip():
            return
        if len(text) > self.max_characters:
            raise LocalVoiceError("TTS text exceeds the configured size limit")
        try:
            sounddevice = import_module("sounddevice")
            for chunk in self._get_voice().synthesize(text):
                sounddevice.play(chunk.audio_float_array, samplerate=chunk.sample_rate, blocking=True)
        except LocalVoiceError:
            raise
        except Exception as error:
            raise LocalVoiceError(f"Piper TTS playback failed: {_failure_detail(error)}") from error

    def diagnostic(self) -> dict[str, Any]:
        voice = self._get_voice()
        return {"provider": self.name, "model": str(self.model_path), "sample_rate": int(voice.config.sample_rate), "cuda": self.use_cuda}
