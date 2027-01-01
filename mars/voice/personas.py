"""One voice for MARS and one for FRIDAY.

A neural Piper voice is used when it has been downloaded (get-voices.cmd).
Otherwise Windows' own voices are used: a male one for MARS, a female one for
FRIDAY. A line starting with "MARS:" or "FRIDAY:" is spoken by that one.
"""

from importlib import import_module
import logging
import os
from pathlib import Path
import re
from typing import Callable

from mars.paths import application_data_dir
from mars.voice.local import LocalVoiceError, WindowsLocalTextToSpeech

logger = logging.getLogger(__name__)

PIPER = {"mars": "en_US-ryan-high", "friday": "en_US-amy-medium"}
WINDOWS = {"mars": ("male", ("David", "Mark", "George", "Ravi")), "friday": ("female", ("Zira", "Hazel", "Heera", "Susan"))}
SPEAKER = re.compile(r"^\s*(MARS|FRIDAY)\s*:\s*", re.I)


def lines(text: str, who: str) -> list[tuple[str, str]]:
    """Split a reply into (speaker, words)."""
    parts: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        found = SPEAKER.match(line)
        if found:
            parts.append((found[1].casefold(), line[found.end():].strip()))
        elif parts:
            parts[-1] = (parts[-1][0], f"{parts[-1][1]} {line.strip()}")
        else:
            parts.append((who, line.strip()))
    return [part for part in parts if part[1]]


def piper_model(who: str) -> Path | None:
    name = os.getenv(f"MARS_{who.upper()}_VOICE") or PIPER[who]
    roots = [application_data_dir().parent / "models" / "piper"]
    if os.getenv("LOCALAPPDATA"):
        roots.append(Path(os.environ["LOCALAPPDATA"]) / "MARS" / "models" / "piper")
    return next((root / f"{name}.onnx" for root in roots if (root / f"{name}.onnx").is_file()), None)


class PersonaVoice(WindowsLocalTextToSpeech):
    def __init__(self, voice: str = "default", **options) -> None:
        super().__init__(voice, **options)
        self.who: Callable[[], str] = lambda: "mars"  # The app says who is answering.
        self._neural: dict[str, object] = {}

    def speak(self, text: str) -> None:
        self._cancel.clear()
        for who, words in lines(text, self.who()):
            if self._cancel.is_set():
                return
            if not self._speak_neural(who, words):
                self._choose_windows_voice(who)
                super().speak(words)

    def _speak_neural(self, who: str, words: str) -> bool:
        model = piper_model(who)
        if model is None:
            return False
        try:
            sounddevice = import_module("sounddevice")
            if who not in self._neural:
                self._neural[who] = import_module("piper").PiperVoice.load(str(model))
            for chunk in self._neural[who].synthesize(words):
                sounddevice.play(chunk.audio_float_array, samplerate=chunk.sample_rate)
                seconds = len(chunk.audio_float_array) / chunk.sample_rate
                if self._cancel.wait(seconds + 0.1):
                    sounddevice.stop()
                    break
                sounddevice.wait()
            return True
        except Exception as error:  # A broken download must not leave MARS silent.
            logger.warning("Neural voice for %s failed: %s", who, str(error)[:200])
            return False

    def _choose_windows_voice(self, who: str) -> None:
        if self.voice != "default":
            return  # The owner picked one voice for everything.
        try:
            engine = self._get_engine()
            gender, names = WINDOWS[who]
            if self._backend == "windows_sapi_system_speech":
                voices = [item.VoiceInfo for item in engine.GetInstalledVoices() if item.Enabled]
                chosen = next((v for n in names for v in voices if n in v.Name), None) or next(
                    (v for v in voices if str(v.Gender).casefold() == gender), None)
                if chosen:
                    engine.SelectVoice(chosen.Name)
            else:
                voices = engine.getProperty("voices")
                chosen = next((v for n in names for v in voices if n in v.name), None)
                if chosen:
                    engine.setProperty("voice", chosen.id)
        except (LocalVoiceError, Exception) as error:
            logger.warning("Voice choice failed: %s", str(error)[:200])
