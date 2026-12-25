"""The owner's approved apps and folders, kept in an editable JSON file."""

import json
from pathlib import Path

DEFAULTS = {
    "apps": {
        "chrome": "chrome",
        "edge": "msedge",
        "whatsapp": "whatsapp:",
        "vs code": "code",
        "notepad": "notepad",
        "paint": "mspaint",
        "settings": "ms-settings:",
        "file explorer": "explorer",
    },
    "city": "",
    "calendar_ics": "",
    "contacts": {"example": {"phone": "910000000000", "email": "name@example.com"}},
    "routines": {"start work": ["open chrome", "open gmail", "open vs code"]},
    "folders": ["~/Downloads", "~/Documents", "~/OneDrive/Documents", "~/OneDrive/문서", "~/Desktop", "~/OneDrive/Desktop", "~"],
}
DEFAULT_PATH = Path(__file__).resolve().parents[2] / "mars-settings.json"


def load(path: Path = DEFAULT_PATH) -> dict:
    """Read on every command, so edits apply without restarting MARS."""
    if not path.exists():
        path.write_text(json.dumps(DEFAULTS, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
        apps = {str(k).casefold(): str(v) for k, v in value.get("apps", {}).items()}
        folders = [Path(str(item)).expanduser() for item in value.get("folders", [])]
        contacts = {str(k).casefold(): dict(v) for k, v in value.get("contacts", {}).items()}
        routines = {str(k).casefold(): [str(step) for step in v] for k, v in value.get("routines", DEFAULTS["routines"]).items()}
        city, calendar = str(value.get("city", "")), str(value.get("calendar_ics", ""))
    except (OSError, ValueError, AttributeError, TypeError) as error:
        raise RuntimeError(f"{path.name} could not be read. Check its commas and quotes.") from error
    return {"apps": apps, "folders": folders, "contacts": contacts, "routines": routines, "city": city, "calendar_ics": calendar}
