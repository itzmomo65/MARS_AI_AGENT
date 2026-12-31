"""Remember which window the owner was using, and move the pointer honestly."""

import ctypes
import sys
from threading import Thread
from time import sleep

# Overlays such as Alt+Tab are not windows anyone can type into.
SHELL = {"", "MARS", "FRIDAY workspace", "Program Manager", "Task Switching", "Task View", "Search", "Start", "Snipping Tool Overlay",
         "Notification Center", "Quick settings", "System tray overflow window."}
_last: tuple[int, str] | None = None


def _user32():
    if sys.platform != "win32":
        raise RuntimeError("This action works only on Windows")
    return ctypes.windll.user32


def _current() -> tuple[int, str]:
    user32 = _user32()
    handle = int(user32.GetForegroundWindow())
    title = ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(handle, title, 256)
    return handle, title.value


def watch() -> None:
    """Track the last window that was not MARS, so commands can go back to it."""
    if sys.platform != "win32":
        return

    def work() -> None:
        global _last
        while True:
            handle, title = _current()
            if title not in SHELL:
                _last = (handle, title)
            sleep(0.3)

    Thread(target=work, name="mars-window-watch", daemon=True).start()


def target() -> tuple[int, str]:
    """The window to act on, brought to the front if MARS is covering it."""
    user32 = _user32()
    handle, title = _current()
    if title not in SHELL:
        return handle, title
    if _last is None or not user32.IsWindow(_last[0]):
        raise RuntimeError("Click the window you want once, then ask again")
    handle, title = _last
    if user32.IsIconic(handle):
        user32.ShowWindow(handle, 9)
    user32.keybd_event(0x12, 0, 0, 0)  # A tap of Alt lets Windows accept the switch.
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(handle)
    sleep(0.4)
    if int(user32.GetForegroundWindow()) != handle:
        raise RuntimeError(f"Windows would not switch to {title}. Click it once, then ask again")
    return handle, title


def move_pointer(dx: int = 0, dy: int = 0, spot: str = "") -> str:
    """Move the pointer and report what really happened."""
    from ctypes import wintypes

    user32 = _user32()
    before = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(before))
    if spot:
        width, height = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        across, down = {"center": (0.5, 0.5), "top left": (0.02, 0.02), "top right": (0.98, 0.02),
                        "bottom left": (0.02, 0.9), "bottom right": (0.98, 0.9)}[spot]
        x, y = int(width * across), int(height * down)
    else:
        x, y = before.x + dx, before.y + dy
    user32.SetCursorPos(x, y)
    after = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(after))
    if (after.x, after.y) == (before.x, before.y):
        return "The pointer did not move. It may be at the edge, or Windows blocked it."
    return "Moved."
