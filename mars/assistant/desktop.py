"""Windows actions. Each runs only after a command the owner gave directly."""

import ctypes
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def _require_windows() -> None:
    if sys.platform != "win32":
        raise RuntimeError("This action works only on Windows")


def launch(target: str) -> None:
    _require_windows()
    os.startfile(shutil.which(target) or target)  # type: ignore[attr-defined]


def open_document(path: Path) -> None:
    _require_windows()
    os.startfile(path)  # type: ignore[attr-defined]


def volume(action: str) -> None:
    _require_windows()
    key, presses = {"up": (0xAF, 5), "down": (0xAE, 5), "mute": (0xAD, 1)}[action]
    for _ in range(presses):
        ctypes.windll.user32.keybd_event(key, 0, 0, 0)
        ctypes.windll.user32.keybd_event(key, 0, 2, 0)


def lock() -> None:
    _require_windows()
    if not ctypes.windll.user32.LockWorkStation():
        raise RuntimeError("Windows refused to lock the screen")


def grab_screen():
    _require_windows()
    try:
        from PIL import ImageGrab
    except ImportError as error:
        raise RuntimeError("Screen capture needs Pillow: python -m pip install pillow") from error
    return ImageGrab.grab()


def screenshot(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"screenshot-{datetime.now():%Y%m%d-%H%M%S}.png"
    grab_screen().save(path)
    return path.resolve()


def foreground_window() -> tuple[int, str]:
    _require_windows()
    handle = ctypes.windll.user32.GetForegroundWindow()
    title = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetWindowTextW(handle, title, 256)
    return int(handle), title.value


def interact(handle: int, action: str, value: str = "") -> str:
    """Run UI Automation in a clean process, so COM setup cannot clash with MARS."""
    _require_windows()
    try:
        done = subprocess.run(
            [sys.executable, "-m", "mars.assistant.ui", str(handle), action, value],
            capture_output=True, text=True, encoding="utf-8", timeout=40,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("That window took too long to respond") from error
    try:
        reply = json.loads(done.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError) as error:
        raise RuntimeError("Window control failed. Install it with: python -m pip install pywinauto") from error
    if not reply["ok"]:
        raise RuntimeError(reply["message"])
    return reply["message"]
