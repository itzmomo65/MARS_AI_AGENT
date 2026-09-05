"""Attended voice pipeline with explicit microphone and wake-word gates."""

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
    ) -> None:
        self.microphone = microphone
        self.stt = stt
        self.tts = tts
        self.wake_word = wake_word
        self.on_text = on_text
        self.speech_timeout = speech_timeout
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
            self.microphone.start()
            audio = self.microphone.capture(self.speech_timeout)
            return self._process_audio(audio)
        except Exception as error:
            self.state = MicrophoneState.ERROR
            raise VoicePipelineError("Voice input failed") from error
        finally:
            self.microphone.stop()
            if self.state != MicrophoneState.ERROR:
                self.state = MicrophoneState.READY

    def listen_for_wake_word(self, audio: AudioChunk) -> bool:
        if self.state == MicrophoneState.DISABLED:
            return False
        return self.wake_word.detect(audio)

    def _process_audio(self, audio: AudioChunk) -> str:
        self.state = MicrophoneState.PROCESSING
        text = self.stt.transcribe(audio).strip()
        if not text:
            raise VoicePipelineError("No speech detected")
        response = self.on_text(text)
        self.tts.speak(response)
        return response
