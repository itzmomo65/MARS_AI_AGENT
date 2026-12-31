"""Testing and safekeeping: the simulated Uno's test list, the real board's messages and backups."""

import os
import re
import shutil
import subprocess
import time
from collections import deque
from pathlib import Path
from threading import Lock, Thread

PIN = re.compile(r"D(?:[0-9]|1[0-3])|A[0-5]")
WANTS = {"on", "off", "blink"}
FIXES = 3


def checks(raw) -> list[dict]:
    """The design's tests, cleaned. A test a model wrote badly is dropped, not trusted."""
    good = []
    for item in raw if isinstance(raw, list) else []:
        try:
            inputs = {str(k).upper(): int(v) for k, v in (item.get("set") or {}).items()}
            expect = {str(k).upper(): str(v).lower() for k, v in (item.get("expect") or {}).items()}
            ms = int(item.get("ms") or 300)
            serial = str(item.get("serial") or "")[:60]
            if (not (expect or serial) or not all(PIN.fullmatch(p) for p in [*inputs, *expect]) or not set(expect.values()) <= WANTS
                    or not all(0 <= v <= 1023 for v in inputs.values())):
                continue
            good.append({"name": str(item.get("name") or "test")[:60], "set": inputs, "expect": expect, "serial": serial,
                         "ms": min(max(ms, 50), 5000)})
        except (AttributeError, TypeError, ValueError):
            continue
    return good[:8]


def firmware(folder: Path, sketch: Path) -> str:
    """The compiled program, only when it is at least as new as the code."""
    built = folder / ".pio" / "build" / "uno" / "firmware.hex"
    if not built.is_file() or built.stat().st_mtime < sketch.stat().st_mtime:
        raise ValueError("Compile the design first")
    return built.read_text(encoding="ascii", errors="ignore")


def usb_ports() -> list[tuple[str, str]]:
    from serial.tools import list_ports  # Comes with PlatformIO.

    return [(p.device, p.description) for p in list_ports.comports() if p.vid is not None]


def read_board(speed: int, say, cancelled, seconds: float = 10) -> None:
    """Show what a plugged-in board prints. It only listens: nothing is sent to the board."""
    import serial

    ports = usb_ports()
    if not ports:
        raise ValueError("No board found. Plug it in with a data USB cable")
    port, name = ports[0]
    say(f"Listening to {name} on {port} at {speed} for {seconds:g} seconds…\n" + (f"({len(ports) - 1} other USB port(s) ignored)\n" if len(ports) > 1 else ""))
    heard = False
    with serial.Serial(port, speed, timeout=0.3) as board:
        end = time.monotonic() + seconds
        while time.monotonic() < end and not cancelled():
            if data := board.read(256):
                heard = True
                say(data.decode("utf-8", "replace"))
    say("\nDone." if heard else "\nThe board sent nothing. The code needs Serial.begin and Serial.println to print.")


def speed(sketch: str) -> int:
    found = re.search(r"Serial\.begin\(\s*(\d{3,7})", sketch)
    return int(found[1]) if found else 9600


def quiet() -> dict:
    """No console window flashes up on Windows."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def _git(folder: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    # Hooks are turned off: a project's files must never run a program.
    command = ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false", "-c", "user.name=MARS",
               "-c", "user.email=mars@localhost", *args]
    return subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=timeout, **quiet())


def save_version(folder: Path, message: str) -> str:
    """Keep this state of the project in its own Git history on this PC."""
    if not shutil.which("git"):
        return "Git is not installed, so no version was saved."
    ignore = folder / ".gitignore"
    old = ignore.read_text(encoding="utf-8") if ignore.is_file() else ""
    if ".pio/" not in old.split():
        ignore.write_text(old.rstrip("\n") + "\n.pio/\n", encoding="utf-8")
    if not (folder / ".git").is_dir() and _git(folder, "init").returncode:
        return "Git could not start a history here."
    _git(folder, "add", "-A")
    if not _git(folder, "status", "--porcelain").stdout.strip():
        return "Already saved: nothing has changed."
    done = _git(folder, "commit", "-m", message[:200])
    return "Version saved on this PC." if done.returncode == 0 else "Git could not save: " + done.stderr.strip()[-200:]


def remote(folder: Path) -> str:
    found = _git(folder, "remote", "get-url", "origin") if (folder / ".git").is_dir() else None
    return found.stdout.strip() if found and found.returncode == 0 else ""


def push(folder: Path) -> str:
    done = _git(folder, "push", "-u", "origin", "HEAD", timeout=180)
    return "Backed up to GitHub." if done.returncode == 0 else "GitHub refused the backup:\n" + done.stderr.strip()[-600:]


# The only things ever sent to a board: the tuning words its own code understands.
SAY = re.compile(r"list|save|reset|set [a-z_]{1,12} -?\d{1,5}")


def plug(speed: int):
    """Open the first USB board. Opening the port restarts an Arduino."""
    try:
        import serial
    except ImportError:
        raise ValueError("The USB tool is missing. In the terminal run: python -m pip install pyserial") from None
    ports = usb_ports()
    if not ports:
        raise ValueError("No board found. Plug it in with a data USB cable")
    try:
        return ports[0][0], serial.Serial(ports[0][0], speed, timeout=0.2, write_timeout=1)
    except (OSError, serial.SerialException) as error:
        raise ValueError(f"I could not open {ports[0][0]}. Close other programs that use it ({error})") from None


class Link:
    """A USB connection held open while the owner tunes. It closes itself when nobody is looking."""

    def __init__(self, opener=plug, idle: float = 15):
        self.opener, self.idle = opener, idle
        self.board, self.name, self.seen = None, "", 0.0
        self.lines: deque[str] = deque(maxlen=200)
        self.lock = Lock()

    def open(self, speed: int) -> str:
        self.close()
        self.name, board = self.opener(speed)
        with self.lock:
            self.board, self.seen = board, time.monotonic()
            self.lines.clear()
        Thread(target=self._listen, args=(board,), name="mars-usb", daemon=True).start()
        return self.name

    def _listen(self, board) -> None:
        try:
            while self.board is board and time.monotonic() - self.seen < self.idle:
                if line := board.readline().decode("ascii", "replace").strip():
                    self.lines.append(line[:120])
        except Exception:  # The cable was pulled, or close() ran.
            pass
        if self.board is board:
            self.close()

    def poll(self) -> list[str]:
        if not self.board:
            raise ValueError("The board is not connected")
        self.seen = time.monotonic()
        got = []
        while self.lines:
            got.append(self.lines.popleft())
        return got

    def send(self, text: str) -> None:
        if not SAY.fullmatch(text):
            raise ValueError("That is not a tuning command")
        if not self.board:
            raise ValueError("The board is not connected")
        try:
            self.board.write((text + "\n").encode("ascii"))
        except Exception:
            self.close()
            raise ValueError("The board stopped answering. Check the cable") from None

    def close(self) -> None:
        with self.lock:
            board, self.board = self.board, None
        if board:
            try:
                board.close()
            except OSError:
                pass


def tuned(sketch: str, values: dict) -> tuple[str, int]:
    """The sketch with new starting values in its settings table, kept inside each setting's limits."""
    changed = 0

    def put(found) -> str:
        nonlocal changed
        name, old, low, high = found[1], int(found[2]), int(found[3]), int(found[4])
        new = values.get(name)
        if name == "run" or type(new) is not int or not low <= new <= high or new == old:
            return found[0]
        changed += 1
        return f'{{"{name}", {new}, {low}, {high}}}'

    return re.sub(r'\{"([a-z_]{1,12})",\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\}', put, sketch), changed
