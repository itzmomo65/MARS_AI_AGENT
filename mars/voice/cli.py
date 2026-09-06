"""Voice mode status without silently activating a microphone."""

from mars.voice.interfaces import MicrophoneState, SimpleWakeWordDetector


def voice_status(enabled: bool = False, wake_word: str = "ARISE", stt: str = "local", tts: str = "local", *, hands_free: bool = False, enrolled: bool = False) -> str:
    state = MicrophoneState.READY.value if enabled else MicrophoneState.DISABLED.value
    return "\n".join((
        "VOICE MODE",
        f"Microphone: {state}",
        f"Wake word: {wake_word}",
        f"STT: {stt}",
        f"TTS: {tts}",
        f"Wake listener: {'configured (requires explicit launcher --hands-free)' if hands_free else 'disabled'}",
        f"Owner voice: {'enrolled' if enrolled else 'not enrolled'}",
    ))
