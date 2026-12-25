"""Say which parts of MARS are ready, so failures are easy to find."""

from importlib.util import find_spec
import json
from urllib.request import urlopen

PARTS = {"faster_whisper": "speech recognition", "vosk": "wake word and stop", "pywinauto": "clicking and typing",
         "PIL": "screenshots", "pypdf": "PDF reading", "pdf2docx": "PDF to Word", "pystray": "tray icon"}


def run(settings) -> str:
    missing = [f"{what} (python -m pip install {'pillow' if name == 'PIL' else name.replace('_', '-')})"
               for name, what in PARTS.items() if find_spec(name) is None]
    try:
        with urlopen(f"{settings.local_base_url.rstrip('/')}/models", timeout=5) as response:
            models = {item.get("id") for item in json.loads(response.read()).get("data", [])}
        model = "Model is ready." if settings.local_model in models else f"Model {settings.local_model} is not downloaded."
    except (OSError, ValueError, AttributeError):
        model = "Ollama is not running."
    parts = "All parts are installed." if not missing else "Missing: " + "; ".join(missing) + "."
    return f"{model} {parts} Errors are recorded in data/mars.log."
