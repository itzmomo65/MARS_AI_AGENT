"""Small offline keyword spotter (Vosk) limited to a few fixed phrases."""

from importlib import import_module
import json
import logging

logger = logging.getLogger(__name__)
_model = None


def load_model():
    """Return the shared small English model, or None when Vosk is not usable."""
    global _model
    if _model is None:
        try:
            vosk = import_module("vosk")
            vosk.SetLogLevel(-1)
            _model = vosk.Model(lang="en-us")  # Downloads about 40 MB the first time.
        except Exception as error:
            logger.warning("Keyword spotter unavailable: %s", str(error)[:200])
            _model = False
    return _model or None


class Spotter:
    def __init__(self, phrases: list[str], sample_rate: int = 16_000, model=None) -> None:
        vosk = import_module("vosk")
        self.phrases = phrases
        self.recognizer = vosk.KaldiRecognizer(model or load_model(), sample_rate, json.dumps([*phrases, "[unk]"]))

    def feed(self, data: bytes) -> str:
        """Add audio; return a phrase once it has been heard."""
        if self.recognizer.AcceptWaveform(data):
            text = json.loads(self.recognizer.Result()).get("text", "")
        else:
            text = json.loads(self.recognizer.PartialResult()).get("partial", "")
        return next((p for p in self.phrases if p in text), "")

    def final(self) -> str:
        text = json.loads(self.recognizer.FinalResult()).get("text", "")
        return next((p for p in self.phrases if p in text), "")


class SpottedWakeWordDetector:
    """Listen only for the wake word; fall back to the speech model without Vosk."""

    def __init__(self, fallback) -> None:
        self.fallback = fallback
        self.last_transcription = ""

    def detect(self, audio) -> bool:
        if load_model() is None:
            found = self.fallback.detect(audio)
            self.last_transcription = self.fallback.last_transcription
            return found
        spotter = Spotter(["arise mars", "arise"], audio.sample_rate)
        heard = spotter.feed(audio.data) or spotter.final()
        self.last_transcription = heard
        return bool(heard)
