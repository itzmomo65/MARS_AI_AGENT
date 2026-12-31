"""Explicit, bounded hands-free loop; audio is transient and never persisted."""

from enum import StrEnum
import logging
import os
from threading import Event, Thread
from time import monotonic

from mars.voice.interfaces import AudioChunk, MicrophoneState
from mars.voice.pipeline import VoicePipeline, VoicePipelineError
from mars.voice import spotter
from mars.voice.speaker import SpeakerVerifier

logger = logging.getLogger(__name__)


class HandsFreeState(StrEnum):
    DISABLED = "disabled"
    READY = "ready"
    LISTENING = "listening"
    VERIFYING = "verifying"
    PROCESSING = "processing"
    TRANSCRIBING = "transcribing"
    SPEAKING = "speaking"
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
        self.partial_text = ""
        self.heard, self.heard_at = "", 0.0  # The last finished sentence, for the subtitle.
        self.talked_since = lambda began: False  # The app says when it has been speaking.
        self.wake_report = ""
        self._preview: Thread | None = None
        self._stop, self._thread = Event(), None
        self.workspace = None  # While its page is open, no wake word is needed.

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
        if self.state == HandsFreeState.DISABLED:
            return False
        if not self.pipeline.listen_for_wake_word(audio):
            heard = str(getattr(self.pipeline, "last_wake_transcription", ""))
            self._report(f"Heard '{heard[:60]}', not the wake word" if heard else "Heard a sound, but no words (too quiet?)")
            return False
        self.state = HandsFreeState.VERIFYING
        try:
            result = self.verifier.verify_speaker(audio)
        except ValueError:
            self._report("Heard the wake word, but the audio was unclear for the voice check")
            self.state = HandsFreeState.READY
            return False
        if not result.verified:
            score = getattr(result, "score", None)
            needed = getattr(self.verifier, "threshold", None)
            detail = f" (score {score:.2f}, needs {needed:.2f})" if score is not None and needed is not None else ""
            self._report("Heard the wake word, but your voice did not match" + detail)
            self.state = HandsFreeState.READY
            return False
        self.wake_report = ""
        self.state = HandsFreeState.PROCESSING
        return True

    def _report(self, message: str) -> None:
        """Say why MARS stayed asleep, on this PC's screen and console only."""
        self.wake_report = message
        logger.info("Wake: %s", message)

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
        self.state = HandsFreeState.SPEAKING
        try:
            self._speak_interruptible(response)
        except Exception as error:
            self.pipeline._stage_error("TTS", "Text-to-speech playback failed", error)
        self.state = HandsFreeState.ACTIVE_CONVERSATION
        return response

    def warm_up(self) -> None:
        """Load the speech model before the first word, not during it."""
        stt = self.pipeline.stt
        if not callable(getattr(stt, "transcribe_fast", None)):
            return
        try:
            stt.transcribe_fast(AudioChunk(data=bytes(32_000), sample_rate=16_000))
            logger.info("Speech model ready on %s (%s)", getattr(stt, "runtime_device", "unknown"), getattr(stt, "runtime_compute_type", "unknown"))
        except Exception as error:
            logger.warning("Speech model warm-up failed: %s", str(error)[:240])

    def _live_words_enabled(self) -> bool:
        # Previews re-transcribe the growing clip. On a CPU that would delay
        # the real answer, so they are automatic only on the graphics card.
        setting = os.getenv("MARS_VOICE_LIVE_WORDS", "auto").casefold()
        if setting in {"0", "false", "no"}:
            return False
        return setting in {"1", "true", "yes"} or getattr(self.pipeline.stt, "runtime_device", None) == "cuda"

    def _show_partial(self, audio: AudioChunk) -> None:
        if self._preview is not None and self._preview.is_alive():
            return

        def work() -> None:
            try:
                text = self.pipeline.stt.transcribe_fast(audio).strip()
            except Exception:
                return  # The final transcription reports real failures.
            if text:
                self.partial_text = text

        self._preview = Thread(target=work, name="mars-live-words", daemon=True)
        self._preview.start()

    def _friday(self) -> bool:
        return self.workspace is not None and self.workspace.listening()

    def _friday_turn(self) -> None:
        """One spoken request inside the workspace."""
        space = self.workspace
        if space.speaking_now():
            self._stop.wait(0.2)  # Never listen to FRIDAY's own voice.
            return
        self.owner_verified, self.state = True, HandsFreeState.ACTIVE_CONVERSATION
        self.partial_text = ""
        began = monotonic()
        audio = self._record(5.0, end_silence=self.pipeline.silence_timeout, live=True, until=lambda: not self._friday())
        if audio is None or not self._friday() or space.speaking_now() or space.spoke_at > began or self.talked_since(began):
            self.partial_text = ""
            return
        self.state = HandsFreeState.TRANSCRIBING
        text = self.pipeline.stt.transcribe(audio).strip()
        self.partial_text = ""
        self.state = HandsFreeState.ACTIVE_CONVERSATION
        if len(text.strip(" .!?")) < 2 or text.casefold().strip(" .!?") in {"thank you", "you", "thanks for watching"}:
            return  # What the speech model tends to "hear" in background noise.
        self.pipeline.last_transcription = text
        self.heard, self.heard_at = text, monotonic()
        if text.casefold().strip(" .!?") in {"go to sleep", "stand by", "stop listening", "sleep"}:
            space.muted = True
        self.process_active_command(text)

    def _record(self, timeout: float, *, end_silence: float, min_seconds: float = 0.0, live: bool = False, until=None):
        microphone = self.pipeline.microphone
        microphone.start()
        try:
            phrase = getattr(microphone, "capture_phrase", None)
            if not callable(phrase) or os.getenv("MARS_VOICE_FIXED_RECORDING") == "1":
                return microphone.capture(min_seconds or timeout)
            on_partial = self._show_partial if live and self._live_words_enabled() else None
            return phrase(timeout, end_silence=end_silence, min_seconds=min_seconds, on_partial=on_partial, should_stop=lambda: self._stop.is_set() or bool(until and until()))
        finally:
            microphone.stop()
            if self._preview is not None:
                self._preview.join()

    def _speak_interruptible(self, text: str) -> None:
        """Speak, and stop if the owner says 'stop' or 'mars stop'."""
        tts = self.pipeline.tts
        microphone = self.pipeline.microphone
        backend = getattr(microphone, "_backend", None)
        # Never listen for "stop" while MARS is itself saying that word.
        if not callable(getattr(tts, "stop", None)) or not callable(backend) or "stop" in text.casefold() or spotter.load_model() is None:
            tts.speak(text)
            return
        done = Event()

        def watch() -> None:
            try:
                rate = microphone.capture_sample_rate
                listener = spotter.Spotter(["mars stop", "stop"], rate)
                with backend().RawInputStream(samplerate=rate, blocksize=rate // 10, device=microphone.device, channels=1, dtype="int16") as stream:
                    while not done.is_set():
                        block, _ = stream.read(rate // 10)
                        if listener.feed(bytes(block)):
                            tts.stop()
                            return
            except Exception as error:
                logger.warning("Stop listener failed: %s", str(error)[:200])

        watcher = Thread(target=watch, name="mars-stop-listener", daemon=True)
        watcher.start()
        try:
            tts.speak(text)
        finally:
            done.set()
            watcher.join(timeout=2)

    def _run(self) -> None:
        self.warm_up()
        while not self._stop.is_set():
            try:
                if self._friday():
                    self._friday_turn()
                    continue
                self.state = HandsFreeState.LISTENING
                wake_audio = self._record(max(5.0, self.listen_seconds), end_silence=0.5, min_seconds=self.listen_seconds, until=self._friday)
                if self._friday():
                    continue
                if wake_audio is None or not self.process_wake_sample(wake_audio):
                    continue
                self.owner_verified = True
                self.state = HandsFreeState.ACTIVE_CONVERSATION
                self.pipeline.tts.speak("Yes, Boss. I'm listening.")
                while not self._stop.is_set() and self.state == HandsFreeState.ACTIVE_CONVERSATION and not self._friday():
                    self.partial_text = ""
                    began = monotonic()
                    command = self._record(self.pipeline.speech_timeout, end_silence=self.pipeline.silence_timeout, live=True)
                    if command is None or self.talked_since(began):
                        self.partial_text = ""
                        continue
                    self.state = HandsFreeState.TRANSCRIBING
                    try:
                        text = self.pipeline.stt.transcribe(command).strip()
                    except Exception as error:
                        self.partial_text = ""
                        self.pipeline._stage_error("STT", "Speech transcription failed", error)
                        self.state = HandsFreeState.ACTIVE_CONVERSATION
                        continue
                    self.state = HandsFreeState.ACTIVE_CONVERSATION
                    self.pipeline.last_transcription = text
                    if not text:
                        self.partial_text = ""
                        continue
                    # Keep the words visible until the history shows them.
                    self.heard, self.heard_at = text, monotonic()
                    self.partial_text = ""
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
