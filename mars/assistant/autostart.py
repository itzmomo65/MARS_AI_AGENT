"""Start MARS quietly when the owner signs in to Windows."""

import base64
import os
from pathlib import Path
import sys

KEPT = ("MARS_VOICE_ENABLED", "MARS_LOCAL_MODEL", "MARS_STT_LANGUAGE", "MARS_STT_MODEL",
        "MARS_SPEAKER_MODEL", "MARS_SPEAKER_VERIFICATION_THRESHOLD")


def _launcher() -> Path:
    appdata = os.getenv("APPDATA")
    if sys.platform != "win32" or not appdata:
        raise RuntimeError("This action works only on Windows")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "MARS Tray.cmd"


def script(python: Path, folder: Path, environment: dict[str, str]) -> str:
    def quote(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    lines = [f"$env:{name}={quote(environment[name])}" for name in KEPT if environment.get(name)]
    lines.append(f"Start-Process -FilePath {quote(str(python))} -ArgumentList '-m','mars.desktop.launcher','--hands-free','--tray' "
                 f"-WorkingDirectory {quote(str(folder))}")
    return "\n".join(lines)


def enable() -> str:
    quiet = Path(sys.executable).with_name("pythonw.exe")
    text = script(quiet if quiet.exists() else Path(sys.executable), Path(__file__).resolve().parents[2], dict(os.environ))
    # Encoded so that a Korean folder name survives the command window.
    encoded = base64.b64encode(text.encode("utf-16-le")).decode("ascii")
    _launcher().write_text(f"@echo off\r\npowershell.exe -NoProfile -WindowStyle Hidden -EncodedCommand {encoded}\r\n", encoding="ascii")
    return "MARS will start with Windows and listen from the tray. Say 'stop starting with Windows' to undo it."


def disable() -> str:
    _launcher().unlink(missing_ok=True)
    return "MARS will no longer start with Windows."
