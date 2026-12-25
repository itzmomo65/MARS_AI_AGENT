"""Visible, user-level Windows Startup-folder integration for MARS."""

from pathlib import Path
import base64
import os
import sys


def _startup_directory() -> Path:
    appdata = os.getenv("APPDATA")
    if not appdata:
        raise RuntimeError("Windows APPDATA is unavailable")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def startup_launcher_path() -> Path:
    """Return the visible Windows Startup launcher path."""
    return _startup_directory() / "MARS Hands-Free.cmd"


def _legacy_launcher_path() -> Path:
    return _startup_directory() / "MARS Hands-Free.lnk"


def enable_startup(executable: str | Path | None = None) -> Path:
    target = Path(executable or sys.executable)
    if not target.exists():
        raise ValueError("MARS executable was not found")
    launcher = startup_launcher_path(); launcher.parent.mkdir(parents=True, exist_ok=True)
    # cmd.exe's active legacy code page can corrupt the Korean OneDrive path.
    # Keep the visible Startup file ASCII while encoding a fixed PowerShell
    # payload as UTF-16/base64. The decoded payload contains only this exact
    # executable, its working directory, and --background/--hands-free; no user input or
    # credentials are accepted.
    def quote(value: str) -> str:
        return "'" + value.replace("'", "''") + "'"

    script = "\n".join((
        f"Start-Process -FilePath {quote(str(target))} -ArgumentList '--background','--hands-free' -WorkingDirectory {quote(str(target.parent))}",
    ))
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    lines = ["@echo off", f"powershell.exe -NoProfile -NonInteractive -EncodedCommand {encoded}"]
    launcher.write_text("\r\n".join(lines) + "\r\n", encoding="ascii")
    # Replace only the exact legacy launcher created by MARS. Keeping both
    # would launch two microphone listeners at login.
    _legacy_launcher_path().unlink(missing_ok=True)
    return launcher


def disable_startup() -> bool:
    removed = False
    for launcher in (startup_launcher_path(), _legacy_launcher_path()):
        if launcher.exists():
            launcher.unlink()
            removed = True
    return removed
