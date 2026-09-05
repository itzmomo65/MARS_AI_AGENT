"""Voice mode status without silently activating a microphone."""

from mars.voice.interfaces import MicrophoneState, SimpleWakeWordDetector


def voice_status(enabled: bool = False, wake_word: str = "Hey MARS", stt: str = "mock_stt", tts: str = "mock_tts") -> str:
    state = MicrophoneState.READY.value if enabled else MicrophoneState.DISABLED.value
    return "\n".join((
        "VOICE MODE",
        f"Microphone: {state}",
        f"Wake word: {wake_word}",
        f"STT: {stt}",
        f"TTS: {tts}",
    ))
