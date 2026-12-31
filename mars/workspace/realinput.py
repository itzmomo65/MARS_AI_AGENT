"""Real mouse and keyboard, but only inside FRIDAY's own browser window.

Before every press it checks three things: her window is in front, the point is
on her window, and you have not touched the mouse. Otherwise nothing is pressed.
"""

import ctypes
import sys
from time import sleep

TITLE = "FRIDAY browser"
MOVE, DOWN, UP = 0x0001, 0x0002, 0x0004
KEY_UP, UNICODE = 0x0002, 0x0004
CONTROL, ENTER, LETTER_A = 0x11, 0x0D, 0x41


class Touched(RuntimeError):
    """You moved the mouse, so she lets go."""


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("data", ctypes.c_ulong), ("flags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("extra", ctypes.c_void_p)]


class _Key(ctypes.Structure):
    _fields_ = [("vk", ctypes.c_ushort), ("scan", ctypes.c_ushort), ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong),
                ("extra", ctypes.c_void_p)]


class _Union(ctypes.Union):
    _fields_ = [("mouse", _Mouse), ("key", _Key)]


class _Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ulong), ("value", _Union)]


class RealInput:
    def __init__(self, user32=None, pause=sleep) -> None:
        if not user32:
            user32 = ctypes.windll.user32
            user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        self.user32 = user32
        self.pause = pause

    def window(self) -> int:
        """The browser tab that is showing. Hidden tabs have the same title."""
        found = 0
        handle = self.user32.FindWindowExW(None, None, None, TITLE)
        while handle and not found:
            if self.user32.IsWindowVisible(handle):
                found = handle
            handle = self.user32.FindWindowExW(None, handle, None, TITLE)
        if not found:
            raise RuntimeError("My browser window is not showing")
        return found

    def _front(self, window: int) -> None:
        if self.user32.GetForegroundWindow() != window:
            if tap := getattr(self.user32, "keybd_event", None):
                tap(0x12, 0, 0, 0)  # A tap of Alt lets Windows accept the switch.
                tap(0x12, 0, KEY_UP, 0)
            self.user32.SetForegroundWindow(window)
            self.pause(.2)
        if self.user32.GetForegroundWindow() != window:
            raise RuntimeError("My browser is not the window in front")

    def _send(self, *events: _Input) -> None:
        batch = (_Input * len(events))(*events)
        if self.user32.SendInput(len(events), batch, ctypes.sizeof(_Input)) != len(events):
            raise RuntimeError("Windows blocked the mouse or keyboard")

    def _cursor(self) -> tuple[int, int]:
        point = _Point()
        self.user32.GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    def _glide(self, x: int, y: int) -> None:
        """Move so you can follow it, and stop at once if your hand is on the mouse."""
        start_x, start_y = at = self._cursor()
        for step in range(1, 16):
            if max(abs(a - b) for a, b in zip(self._cursor(), at)) > 3:
                raise Touched("You moved the mouse, so I stopped")
            at = (round(start_x + (x - start_x) * step / 15), round(start_y + (y - start_y) * step / 15))
            self.user32.SetCursorPos(*at)
            self.pause(.015)

    def click(self, css_x: float, css_y: float, scale: float) -> None:
        """Click a spot given in the page's own measure."""
        aware = getattr(self.user32, "SetThreadDpiAwarenessContext", None)
        before = aware(ctypes.c_void_p(-4)) if aware else None  # Real screen dots, whatever Windows scaling is.
        try:
            window = self.window()
            self._front(window)
            corner = _Point(0, 0)
            self.user32.ClientToScreen(window, ctypes.byref(corner))
            x, y = corner.x + round(css_x * scale), corner.y + round(css_y * scale)
            self._glide(x, y)
            under = self.user32.WindowFromPoint(_Point(x, y))
            if self.user32.GetAncestor(under, 2) != window:  # 2: the top window that holds it.
                raise RuntimeError("Something is covering my browser")
            if self.user32.GetForegroundWindow() != window:
                raise RuntimeError("My browser is not the window in front")
            if max(abs(a - b) for a, b in zip(self._cursor(), (x, y))) > 3:
                raise Touched("You moved the mouse, so I stopped")
            self._send(_Input(0, _Union(mouse=_Mouse(flags=DOWN))), _Input(0, _Union(mouse=_Mouse(flags=UP))))
        finally:
            if before:
                aware(ctypes.c_void_p(before))

    def _tap(self, *, vk: int = 0, scan: int = 0) -> tuple[_Input, _Input]:
        flags = UNICODE if scan else 0
        return (_Input(1, _Union(key=_Key(vk=vk, scan=scan, flags=flags))),
                _Input(1, _Union(key=_Key(vk=vk, scan=scan, flags=flags | KEY_UP))))

    def type(self, text: str, enter: bool = False) -> None:
        """Replace what is in the box that was just clicked."""
        window = self.window()
        self._front(window)
        down, up = self._tap(vk=LETTER_A)
        hold, release = self._tap(vk=CONTROL)
        self._send(hold, down, up, release)
        codes = text.replace("\r", "").replace("\n", " ").encode("utf-16-le")
        for i in range(0, len(codes), 2):
            if self.user32.GetForegroundWindow() != window:  # Never type into another program.
                raise RuntimeError("Another window came in front, so I stopped typing")
            self._send(*self._tap(scan=int.from_bytes(codes[i:i + 2], "little")))
            self.pause(.01)
        if enter:
            if self.user32.GetForegroundWindow() != window:
                raise RuntimeError("Another window came in front, so I did not press Enter")
            self._send(*self._tap(vk=ENTER))


def available() -> RealInput | None:
    return RealInput() if sys.platform == "win32" else None
