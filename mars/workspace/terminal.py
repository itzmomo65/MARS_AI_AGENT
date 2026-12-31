"""A PowerShell window inside the workspace. Only the owner runs commands in it.

FRIDAY may put a suggestion in the box, but no model has a way to press Enter.
"""

import os
from pathlib import Path
import subprocess
from threading import Lock, Thread, Timer

LIMIT = 20_000
SECONDS = 600


class Terminal:
    def __init__(self) -> None:
        self.cwd: Path | None = None
        self.home: Path | None = None
        self.text = ""
        self.process: subprocess.Popen | None = None
        self.lock = Lock()

    def follow(self, folder: Path) -> None:
        """Start in the current project, and move when the project changes."""
        folder.mkdir(parents=True, exist_ok=True)
        if folder != self.home:
            self.home = self.cwd = folder

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def state(self) -> dict:
        return {"output": self.text, "running": self.running(), "cwd": str(self.cwd or "")}

    def add(self, text: str) -> None:
        with self.lock:
            self.text = (self.text + text)[-LIMIT:]

    def run(self, command: str) -> None:
        command = command.strip()
        if not command:
            return
        if self.running():
            raise ValueError("Something is still running. Press Stop first")
        if command.casefold() in {"cls", "clear"}:
            self.text = ""
            return
        self.add(f"\n> {command}\n")
        if command.casefold() == "cd" or command.casefold().startswith("cd "):
            wanted = command[2:].strip().strip("\"'")
            target = (self.cwd / os.path.expanduser(wanted)).resolve() if wanted else self.home
            if target.is_dir():
                self.cwd = target
                self.add(f"Now in {target}\n")
            else:
                self.add("There is no such folder\n")
            return
        shell = ["powershell", "-NoProfile", "-NonInteractive", "-Command"] if os.name == "nt" else ["bash", "-c"]
        self.process = subprocess.Popen([*shell, command], cwd=self.cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, errors="replace",
                                        creationflags=0x08000000 if os.name == "nt" else 0,
                                        start_new_session=os.name != "nt")
        limit = Timer(SECONDS, self.stop)
        limit.daemon = True
        limit.start()
        Thread(target=self._read, args=(self.process, limit), name="friday-terminal", daemon=True).start()

    def _read(self, process: subprocess.Popen, limit: Timer) -> None:
        for line in process.stdout:
            self.add(line)
        code = process.wait()
        limit.cancel()
        self.add("Done\n" if code == 0 else f"Ended with code {code}\n")

    def stop(self) -> None:
        if not self.running():
            return
        if os.name == "nt":  # The programs it started must end too.
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.process.pid)], capture_output=True, creationflags=0x08000000)
        else:
            os.killpg(self.process.pid, 9)
        self.add("Stopped\n")
