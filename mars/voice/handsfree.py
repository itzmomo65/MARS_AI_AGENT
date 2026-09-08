"""Explicit, bounded hands-free loop; audio is transient and never persisted."""

from enum import StrEnum
import logging
from threading import Event, Thread

from mars.voice.interfaces import MicrophoneState
from mars.voice.pipeline import VoicePipeline, VoicePipelineError
from mars.voice.speaker import SpeakerVerifier

logger = logging.getLogger(__name__)


class HandsFreeState(StrEnum):
    DISABLED = "disabled"
    READY = "ready"
    LISTENING = "listening"
    VERIFYING = "verifying"
    PROCESSING = "processing"
    ACTIVE_CONVERSATION = "active_conversation"
    ERROR = "error"


class HandsFreeVoiceService:
    def __init__(self, pipeline: VoicePipeline, verifier: SpeakerVerifier, *, enabled: bool = False, listen_seconds: float = 2.0) -> None:
        if listen_seconds <= 0:
            raise ValueError("Wake listening duration must be positive")
        self.pipeline, self.verifier, self.listen_seconds = pipeline, verifier, listen_seconds
        self.state = HandsFreeState.READY if enabled else HandsFreeState.DISABLED
        self.last_error: str | None = None
        self.last_error_stage: str | None = None
        self.owner_verified = False
        self._stop, self._thread = Event(), None

    def start(self) -> None:
        if self.state == HandsFreeState.LISTENING:
            return
        if not self.verifier.is_enrolled():
            self.state = HandsFreeState.ERROR; self.last_error = "Owner voice enrollment is required"; return
        self.pipeline.enable(); self._stop.clear(); self.state = HandsFreeState.READY
        self._thread = Thread(target=self._run, name="mars-hands-free", daemon=True); self._thread.start()

    def stop(self) -> None:
        self._stop.set(); self.pipeline.disable(); self.state = HandsFreeState.DISABLED

    def process_wake_sample(self, audio) -> bool:
        """One bounded cycle, useful for tests and attended diagnostics."""
        if self.state == HandsFreeState.DISABLED or not self.pipeline.listen_for_wake_word(audio):
            return False
        self.state = HandsFreeState.VERIFYING
        try:
            result = self.verifier.verify_speaker(audio)
        except ValueError:
            self.state = HandsFreeState.READY
            return False
        if not result.verified:
            self.state = HandsFreeState.READY
            return False
        self.state = HandsFreeState.PROCESSING
        return True

    def process_active_command(self, text: str) -> str:
        """Process one already-transcribed command in an owner session."""
        if not self.owner_verified or self.state != HandsFreeState.ACTIVE_CONVERSATION:
            raise VoicePipelineError("No verified active voice session")
        normalized = text.casefold().strip(" .!?")
        if normalized in {"go to sleep", "stand by", "stop listening", "sleep"}:
            self.pipeline.tts.speak("Standing by.")
            self.owner_verified = False
            self.state = HandsFreeState.READY
            return "Standing by."
        self.state = HandsFreeState.PROCESSING
        try:
            response = self.pipeline.on_text(text)
        except Exception as error:
            self.pipeline._stage_error("LLM", "Local model response failed", error)
            self.state = HandsFreeState.READY
            return "I couldn't process that command."
        try:
            self.pipeline.tts.speak(response)
        except Exception as error:
            self.pipeline._stage_error("TTS", "Text-to-speech playback failed", error)
        self.state = HandsFreeState.ACTIVE_CONVERSATION
        return response

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.state = HandsFreeState.LISTENING
                self.pipeline.microphone.start()
                wake_audio = self.pipeline.microphone.capture(self.listen_seconds)
                self.pipeline.microphone.stop()
                if not self.process_wake_sample(wake_audio):
                    continue
                self.owner_verified = True
                self.state = HandsFreeState.ACTIVE_CONVERSATION
                self.pipeline.tts.speak("Yes, Boss. I'm listening.")
                while not self._stop.is_set() and self.state == HandsFreeState.ACTIVE_CONVERSATION:
                    self.pipeline.microphone.start()
                    command = self.pipeline.microphone.capture(self.pipeline.speech_timeout)
                    self.pipeline.microphone.stop()
                    try:
                        text = self.pipeline.stt.transcribe(command).strip()
                    except Exception as error:
                        self.pipeline._stage_error("STT", "Speech transcription failed", error)
                    self.pipeline.last_transcription = text
                    if not text:
                        continue
                    self.process_active_command(text)
                    if self.state == HandsFreeState.READY:
                        break
            except (VoicePipelineError, ValueError, RuntimeError) as error:
                # A missed command or a transient local provider/device error
                # must not silently disable the attended wake listener.  No
                # audio is retained; the next bounded wake window starts fresh.
                self.pipeline.microphone.stop(); self.owner_verified = False; self.last_error = str(error)[:300]
                self.last_error_stage = self.pipeline.last_error_stage or "MICROPHONE"
                self.pipeline.state = MicrophoneState.READY
                self.state = HandsFreeState.READY
                logger.warning("MARS hands-free voice cycle failed; returning to wake wait: %s", self.last_error)
