"""Attended voice pipeline with explicit microphone and wake-word gates."""

import logging
import struct
from typing import Callable

from mars.voice.interfaces import (
    AudioChunk,
    MicrophoneState,
    SpeechToTextProvider,
    TextToSpeechProvider,
    VoiceInput,
    WakeWordDetector,
)


class VoicePipelineError(RuntimeError):
    pass


logger = logging.getLogger(__name__)


class VoicePipeline:
    def __init__(
        self,
        microphone: VoiceInput,
        stt: SpeechToTextProvider,
        tts: TextToSpeechProvider,
        wake_word: WakeWordDetector,
        on_text: Callable[[str], str],
        *,
        enabled: bool = False,
        speech_timeout: float = 10.0,
        silence_timeout: float = 2.0,
    ) -> None:
        self.microphone = microphone
        self.stt = stt
        self.tts = tts
        self.wake_word = wake_word
        self.on_text = on_text
        self.speech_timeout = speech_timeout
        self.silence_timeout = silence_timeout
        self.last_transcription: str | None = None
        self.last_wake_transcription: str = ""
        self.last_error: str | None = None
        self.last_error_stage: str | None = None
        self.last_audio_diagnostics: dict[str, object] = {}
        if speech_timeout <= 0 or silence_timeout <= 0:
            raise ValueError("Voice timeouts must be positive")
        self.state = MicrophoneState.READY if enabled else MicrophoneState.DISABLED

    def enable(self) -> None:
        self.state = MicrophoneState.READY

    def disable(self) -> None:
        self.microphone.stop()
        self.state = MicrophoneState.DISABLED

    def push_to_talk(self) -> str:
        if self.state == MicrophoneState.DISABLED:
            raise VoicePipelineError("Microphone is disabled")
        self.state = MicrophoneState.LISTENING
        try:
            logger.info("MIC_OPEN")
            self.microphone.start()
        except Exception as error:
            self._stage_error("MIC_OPEN", "Microphone stream could not be opened", error)
        try:
            logger.info("MIC_RECORD_START")
            audio = self.microphone.capture(self.speech_timeout)
            logger.info("MIC_RECORD_END")
            return self._process_audio(audio)
        except VoicePipelineError:
            self.state = MicrophoneState.ERROR
            raise
        except Exception as error:
            self._stage_error("MIC_RECORD", "Microphone recording failed", error)
        finally:
            self.microphone.stop()
            if self.state != MicrophoneState.ERROR:
                self.state = MicrophoneState.READY

    def listen_for_wake_word(self, audio: AudioChunk) -> bool:
        if self.state == MicrophoneState.DISABLED:
            return False
        detected = self.wake_word.detect(audio)
        self.last_wake_transcription = str(getattr(self.wake_word, "last_transcription", ""))
        return detected

    def wake_word_push_to_talk(self) -> str:
        """One attended, bounded wake-word check followed by the normal path.

        This intentionally does not create a background listener or retain the
        wake sample. The command itself always flows through ``on_text``.
        """
        if self.state == MicrophoneState.DISABLED:
            raise VoicePipelineError("Microphone is disabled")
        self.state = MicrophoneState.LISTENING
        try:
            logger.info("MIC_OPEN")
            self.microphone.start()
            logger.info("MIC_RECORD_START")
            wake_audio = self.microphone.capture(self.speech_timeout)
            logger.info("MIC_RECORD_END")
            if not self.wake_word.detect(wake_audio):
                raise VoicePipelineError("Wake word was not detected")
            logger.info("MIC_RECORD_START")
            command_audio = self.microphone.capture(self.speech_timeout)
            logger.info("MIC_RECORD_END")
            return self._process_audio(command_audio)
        except VoicePipelineError:
            self.state = MicrophoneState.ERROR
            raise
        except Exception as error:
            self._stage_error("MIC_RECORD", "Microphone recording or wake detection failed", error)
        finally:
            self.microphone.stop()
            if self.state != MicrophoneState.ERROR:
                self.state = MicrophoneState.READY

    def _process_audio(self, audio: AudioChunk) -> str:
        self.state = MicrophoneState.PROCESSING
        samples = struct.unpack(f"<{len(audio.data) // 2}h", audio.data[: len(audio.data) - (len(audio.data) % 2)]) if audio.data else ()
        peak = max((abs(item) for item in samples), default=0)
        rms = (sum(item * item for item in samples) / len(samples)) ** 0.5 if samples else 0.0
        self.last_audio_diagnostics = {
            "sample_rate": audio.sample_rate,
            "channels": 1,
            "dtype": "int16",
            "duration_seconds": round(len(audio.data) / 2 / audio.sample_rate, 3) if audio.sample_rate > 0 else 0.0,
            "peak": peak,
            "rms": round(rms, 2),
            "vad_decision": "speech_candidate" if peak > 0 else "silence",
        }
        device_name = getattr(self.microphone, "selected_device_name", None)
        if device_name:
            self.last_audio_diagnostics["input_device"] = str(device_name)[:160]
        logger.info("AUDIO_VALIDATION")
        if not audio.data or audio.sample_rate <= 0:
            self._plain_error("AUDIO_VALIDATION", "Audio validation failed: no usable microphone audio was captured")
        try:
            logger.info("STT_START")
            text = self.stt.transcribe(audio).strip()
            logger.info("STT_END")
        except Exception as error:
            self._stage_error("STT", "Speech transcription failed", error)
        if not text:
            logger.warning("AUDIO_VALIDATION failed: no speech detected")
            self._plain_error("AUDIO_VALIDATION", "No speech detected. Speak while the recording indicator is active and try again.")
        self.last_transcription = text
        try:
            logger.info("LLM_START")
            response = self.on_text(text)
            logger.info("LLM_END")
        except Exception as error:
            self._stage_error("LLM", "Local model response failed", error)
        try:
            logger.info("TTS_START")
            self.tts.speak(response)
            logger.info("TTS_END")
        except Exception as error:
            self._stage_error("TTS", "Text-to-speech playback failed", error)
        return response

    def _stage_error(self, stage: str, description: str, error: Exception) -> None:
        # Stage names and sanitized exception text aid local diagnosis without
        # logging microphone bytes, transcripts, profiles, or credentials.
        detail = str(error).replace("\n", " ")[:240] or error.__class__.__name__
        logger.warning("%s failed: %s", stage, detail)
        self.last_error_stage = stage
        self.last_error = f"{description}: {detail}"
        self.state = MicrophoneState.ERROR
        raise VoicePipelineError(self.last_error) from error

    def _plain_error(self, stage: str, message: str) -> None:
        self.last_error_stage, self.last_error = stage, message
        self.state = MicrophoneState.ERROR
        raise VoicePipelineError(message)

    def speak_test(self, text: str) -> None:
        """Run one explicit local TTS test through this pipeline only."""
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Speech test text must be non-empty")
        try:
            logger.info("TTS_START")
            self.tts.speak(text)
            logger.info("TTS_END")
        except Exception as error:
            self._stage_error("TTS", "Text-to-speech playback failed", error)
