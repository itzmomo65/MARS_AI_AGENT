"""Voice mode status without silently activating a microphone."""

from mars.voice.interfaces import MicrophoneState, SimpleWakeWordDetector


def voice_status(enabled: bool = False, wake_word: str = "Hey MARS", stt: str = "local", tts: str = "local") -> str:
    state = MicrophoneState.READY.value if enabled else MicrophoneState.DISABLED.value
    return "\n".join((
        "VOICE MODE",
        f"Microphone: {state}",
        f"Wake word: {wake_word}",
        f"STT: {stt}",
        f"TTS: {tts}",
        "Wake word: available only through explicit attended audio input",
    ))
