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
    local_model = os.getenv("MARS_LOCAL_MODEL")
    local_endpoint = os.getenv("MARS_LOCAL_BASE_URL")
    local_timeout = os.getenv("MARS_LLM_TIMEOUT")
    # A plainly named, user-editable .cmd file is intentionally used instead
    # of a hidden scheduled task, service, registry run key, or elevation.
    lines = ["@echo off", 'set "MARS_VOICE_ENABLED=true"']
    # Only non-secret local runtime settings are copied. API keys and any
    # OpenAI configuration are intentionally never written to Startup.
    if local_model:
        lines.append(f'set "MARS_LOCAL_MODEL={local_model}"')
    if local_endpoint:
        lines.append(f'set "MARS_LOCAL_BASE_URL={local_endpoint}"')
    if local_timeout:
        lines.append(f'set "MARS_LLM_TIMEOUT={local_timeout}"')
    lines.append(f'start "MARS" "{target}" --hands-free')
    launcher.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    return launcher


def disable_startup() -> bool:
    launcher = startup_launcher_path()
    if launcher.exists(): launcher.unlink(); return True
    return False
