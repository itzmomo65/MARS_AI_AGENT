"""Visible, user-level Windows Startup-folder integration for MARS."""

from pathlib import Path
import ctypes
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


def _windows_short_path(path: Path) -> str:
    """Return an ASCII-safe alias for an ordinary Windows command file."""
    required = ctypes.windll.kernel32.GetShortPathNameW(str(path), None, 0)
    if not required:
        raise RuntimeError("Windows could not resolve the packaged MARS path")
    buffer = ctypes.create_unicode_buffer(required)
    if not ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, required):
        raise RuntimeError("Windows could not create a Startup-safe MARS path")
    return buffer.value


def enable_startup(executable: str | Path | None = None) -> Path:
    target = Path(executable or sys.executable)
    if not target.exists():
        raise ValueError("MARS executable was not found")
    launcher = startup_launcher_path(); launcher.parent.mkdir(parents=True, exist_ok=True)
    # cmd.exe reads ordinary batch files through the active legacy code page.
    # The exact Windows short-path alias keeps the visible command file ASCII,
    # so the Korean OneDrive component cannot be corrupted at sign-in. It is
    # not a shell feature: only this fixed executable target and --hands-free
    # argument are written, with no model settings or credentials.
    target_alias = _windows_short_path(target)
    lines = ["@echo off", f'start "MARS" "{target_alias}" --hands-free']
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
