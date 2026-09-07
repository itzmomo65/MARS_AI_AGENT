"""Visible, user-level Windows Startup-folder integration for MARS."""

from pathlib import Path
import os
import sys


def startup_launcher_path() -> Path:
    appdata = os.getenv("APPDATA")
    if not appdata:
        raise RuntimeError("Windows APPDATA is unavailable")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "MARS Hands-Free.cmd"


def enable_startup(executable: str | Path | None = None) -> Path:
    target = Path(executable or sys.executable)
    if not target.exists():
        raise ValueError("MARS executable was not found")
    launcher = startup_launcher_path(); launcher.parent.mkdir(parents=True, exist_ok=True)
    # A plainly named, user-editable .cmd file is intentionally used instead
    # of a hidden scheduled task, service, registry run key, or elevation.
    # Configuration is loaded from MARS's safe per-user AppData file, rather
    # than copied from whichever developer shell created this launcher.
    # API keys and any OpenAI configuration are never stored here.
    lines = ["@echo off", f'start "MARS" "{target}" --hands-free']
    launcher.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return launcher


def disable_startup() -> bool:
    launcher = startup_launcher_path()
    if launcher.exists(): launcher.unlink(); return True
    return False
