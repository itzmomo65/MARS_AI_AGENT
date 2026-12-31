"""Work out how to run a project, and run it: a frontend, a backend, or both.

Only the owner starts this: the Run button, or the box that lets FRIDAY test a project.
"""

from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
from threading import Event, Lock, Thread
from time import monotonic, sleep

# Program: what it is called, and its name in winget, the Windows installer.
TOOLS = {"node": ("Node.js", "OpenJS.NodeJS.LTS"), "npm": ("Node.js", "OpenJS.NodeJS.LTS"), "go": ("Go", "GoLang.Go"),
         "cargo": ("Rust", "Rustlang.Rustup"), "dotnet": (".NET", "Microsoft.DotNet.SDK.8"),
         "java": ("Java", "EclipseAdoptium.Temurin.21.JDK"), "php": ("PHP", "PHP.PHP.8.3"),
         "code": ("VS Code", "Microsoft.VisualStudioCode")}
ENTRIES = ("main.py", "app.py", "server.py", "run.py")
SERVES = re.compile(r"flask|fastapi|django|http\.server|serve_forever|\.listen\(|uvicorn|aiohttp|tornado|bottle")
PAGE_FOLDERS = {"templates", "static", "public", "src", "assets"}  # Pages a program serves itself.


@dataclass
class Part:
    folder: str  # "" is the project itself.
    kind: str
    install: list[list[str]] = field(default_factory=list)
    build: list[str] = field(default_factory=list)
    start: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # What it will really do, to show the owner.
    stamp: str = ""  # Changes when the list of packages does.

    @property
    def name(self) -> str:
        return self.folder or "project"


def _join(folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder else name


def _python(files: dict[str, str], folder: str, names: set[str]) -> Part | None:
    scripts = sorted(n for n in names if n.endswith(".py"))
    entry = "manage.py" if "manage.py" in names else next((n for n in ENTRIES if n in names), scripts[0] if len(scripts) == 1 else "")
    if not entry:
        return None
    part = Part(folder, "python")
    requirements = files.get(_join(folder, "requirements.txt"), files.get("requirements.txt", ""))
    packages = [line.strip() for line in requirements.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    if packages:
        where = "requirements.txt" if _join(folder, "requirements.txt") in files else "../" * len(PurePosixPath(folder).parts) + "requirements.txt"
        part.install = [["{python}", "-m", "venv", ".venv"], ["{venv}", "-m", "pip", "install", "-r", where]]
        part.stamp = hashlib.sha1(requirements.encode()).hexdigest()
        part.notes.append("Installs Python packages: " + ", ".join(packages[:20]))
    python = "{venv}" if packages else "{python}"
    code = files.get(_join(folder, entry), "")
    if entry == "manage.py":
        part.start = [python, entry, "runserver"]
    elif re.search(r"^app\s*=\s*FastAPI\(", code, re.M) and "uvicorn.run" not in code:
        part.start = [python, "-m", "uvicorn", f"{entry[:-3]}:app", "--port", "8000"]
    else:
        part.start = [python, entry]
    return part


def _node(files: dict[str, str], folder: str, names: set[str]) -> Part:
    part = Part(folder, "node")
    try:
        package = json.loads(files[_join(folder, "package.json")])
        assert isinstance(package, dict)
    except (ValueError, KeyError, AssertionError):
        part.notes.append("package.json can't be read")
        return part
    packages = [*(package.get("dependencies") or {}), *(package.get("devDependencies") or {})]
    scripts = package.get("scripts") or {}
    if packages:
        part.install = [["npm", "install"]]
        part.stamp = hashlib.sha1(files[_join(folder, "package.json")].encode()).hexdigest()
        part.notes.append("Installs Node packages: " + ", ".join(packages[:20]))
    if "build" in scripts:
        part.build = ["npm", "run", "build"]
    if "dev" in scripts:
        part.start = ["npm", "run", "dev"]
    elif "start" in scripts:
        part.start = ["npm", "start"]
    else:
        entry = next((n for n in ("server.js", "index.js", "main.js", "app.js") if n in names), "")
        part.start = ["node", entry] if entry else []
    for key in ("preinstall", "install", "postinstall", "dev" if "dev" in scripts else "start"):
        if key in scripts:
            part.notes.append(f"Its '{key}' script runs: {str(scripts[key])[:120]}")
    return part


def detect(files: dict[str, str]) -> list[Part]:
    folders: dict[str, set[str]] = {}
    for name in files:
        path = PurePosixPath(name)
        if len(path.parts) <= 3:
            folders.setdefault("" if len(path.parts) == 1 else path.parent.as_posix(), set()).add(path.name)
    parts: list[Part] = []
    for folder in sorted(folders, key=lambda f: (len(PurePosixPath(f).parts), f)):
        names = folders[folder]
        inside = [p for p in parts if not folder or not p.folder or folder.startswith(p.folder + "/")]
        owned = any(p.kind in {"node", "rust", "dotnet", "go"} and p.folder and folder.startswith(p.folder + "/") for p in inside)
        if owned:
            continue
        if "package.json" in names:
            parts.append(_node(files, folder, names))
        elif part := _python(files, folder, names) if any(n.endswith(".py") for n in names) else None:
            if not any(p.kind == "python" and (not p.folder or folder.startswith(p.folder + "/")) for p in parts):
                parts.append(part)
        elif "go.mod" in names:
            parts.append(Part(folder, "go", start=["go", "run", "."]))
        elif "Cargo.toml" in names:
            parts.append(Part(folder, "rust", start=["cargo", "run"], build=["cargo", "build"]))
        elif any(n.endswith(".csproj") for n in names):
            parts.append(Part(folder, "dotnet", start=["dotnet", "run"], build=["dotnet", "build"]))
        elif "index.php" in names:
            parts.append(Part(folder, "php", start=["php", "-S", "127.0.0.1:8930"]))
        elif len(java := [n for n in names if n.endswith(".java")]) == 1:
            parts.append(Part(folder, "java", start=["java", java[0]]))
        elif "index.html" in names and not PAGE_FOLDERS & set(PurePosixPath(folder).parts):
            parts.append(Part(folder, "static"))
    # A part with nothing to start and no page is not a part.
    parts = [p for p in parts if p.kind == "static" or p.start or p.notes]
    # The backend starts first, so the page finds it ready.
    return sorted(parts, key=lambda p: bool(re.search(r"front|client|web|ui", p.folder, re.I)) or p.kind == "static")


def is_simple(files: dict[str, str], parts: list[Part]) -> bool:
    """One plain script with no packages and no server: run it once and show what it printed."""
    return (len(parts) == 1 and parts[0].kind == "python" and not parts[0].folder and not parts[0].install
            and not SERVES.search("\n".join(c for n, c in files.items() if n.endswith(".py"))))


def refresh_path() -> None:
    """A tool installed a minute ago is found without restarting Windows."""
    if os.name != "nt":
        return
    import winreg
    found = os.environ.get("PATH", "").split(os.pathsep)
    for hive, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(hive, key) as handle:
                value = os.path.expandvars(winreg.QueryValueEx(handle, "Path")[0])
        except OSError:
            continue
        found += [p for p in value.split(os.pathsep) if p and p not in found]
    os.environ["PATH"] = os.pathsep.join(found)


def install_command(tool: str) -> str:
    return f"winget install --id {TOOLS[tool][1]} -e"


def missing(parts: list[Part]) -> list[dict]:
    refresh_path()
    out: dict[str, dict] = {}
    for part in parts:
        for command in (*part.install, part.build, part.start):
            tool = command[0] if command else ""
            if tool in TOOLS and not shutil.which(tool):
                out[TOOLS[tool][0]] = {"name": TOOLS[tool][0], "command": install_command(tool)}
    return list(out.values())


def shown(command: list[str]) -> str:
    return " ".join("python" if word in {"{python}", "{venv}"} else word for word in command)


def plan(parts: list[Part]) -> list[str]:
    """Plain lines saying what Run will do."""
    lines = []
    for part in parts:
        if part.kind == "static":
            lines.append(f"{part.name}: shows the web page")
            continue
        steps = [shown(c) for c in (*part.install, part.start) if c]
        lines.append(f"{part.name}: " + ", then ".join(steps))
        lines += [f"  {note}" for note in part.notes]
    return lines


def environment() -> dict[str, str]:
    """The program gets no API keys from MARS's environment."""
    env = {k: v for k, v in os.environ.items() if not any(word in k.upper() for word in ("KEY", "TOKEN", "SECRET", "PASSWORD"))}
    env.update(PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", BROWSER="none", FORCE_COLOR="0", NO_COLOR="1")
    return env


class AppRunner:
    """Install, start and stop every part of one project."""

    def __init__(self) -> None:
        self.text, self.url, self.busy = "", "", False
        self.processes: list[tuple[Part, subprocess.Popen]] = []
        self.ours: set[int] = set()  # MARS's own ports, never opened as the project's page.
        self.cancel = Event()
        self.lock = Lock()

    def running(self) -> bool:
        return self.busy or any(p.poll() is None for _, p in self.processes)

    def add(self, text: str) -> None:
        with self.lock:
            self.text = (self.text + re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text))[-20_000:]

    def _spawn(self, command: list[str], cwd: Path) -> subprocess.Popen:
        venv = cwd / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        words = [sys.executable if w == "{python}" else str(venv) if w == "{venv}" else w for w in command]
        words[0] = shutil.which(words[0]) or words[0]
        return subprocess.Popen(words, cwd=cwd, env=environment(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                                creationflags=0x08000000 if os.name == "nt" else 0, start_new_session=os.name != "nt")

    def _read(self, process: subprocess.Popen, front: bool) -> None:
        for line in process.stdout:
            self.add(line)
            clean = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", line)
            found = re.search(r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0):(\d{2,5})(/[^\s'\"<>)]*)?", clean)
            if found and int(found[1]) not in self.ours and (front or not self.url):
                self.url = f"http://127.0.0.1:{found[1]}{found[2] or '/'}" if "localhost" not in found[0] else found[0]

    def _step(self, command: list[str], cwd: Path, seconds: float) -> int:
        """Run a command that ends by itself, such as an install."""
        self.add(f"\n> {shown(command)}   ({cwd.name})\n")
        process = self._spawn(command, cwd)
        reader = Thread(target=self._read, args=(process, False), daemon=True)
        reader.start()
        end = monotonic() + seconds
        while process.poll() is None:
            if self.cancel.is_set() or monotonic() > end:
                kill(process)
                self.add("Stopped\n")
                return 1
            sleep(.1)
        reader.join(2)
        return process.returncode

    def _install(self, part: Part, cwd: Path) -> bool:
        stamp = cwd / (".venv" if part.kind == "python" else "node_modules") / ".mars-ok"
        if not part.install or (stamp.is_file() and stamp.read_text() == part.stamp):
            return True
        for command in part.install:
            if self._step(command, cwd, 900):
                return False
        if stamp.parent.is_dir():
            stamp.write_text(part.stamp)
        return True

    def _start(self, folder: Path, parts: list[Part], build: bool) -> list[str]:
        problems = []
        for part in parts:
            if self.cancel.is_set():
                break
            cwd = folder / part.folder if part.folder else folder
            if part.kind == "static":
                continue
            try:
                if not self._install(part, cwd):
                    problems.append(f"{part.name}: installing packages failed")
                    continue
                if build and part.build and self._step(part.build, cwd, 600):
                    problems.append(f"{part.name}: the build failed")
                    continue
                if not part.start:
                    continue
                self.add(f"\n> {shown(part.start)}   ({cwd.name})\n")
                process = self._spawn(part.start, cwd)
            except OSError as error:
                self.add(f"Could not start {part.name}: {error}\n")
                problems.append(f"{part.name} could not start: {error}")
                continue
            self.processes.append((part, process))
            front = bool(re.search(r"front|client|web|ui", part.folder, re.I))
            Thread(target=self._read, args=(process, front), daemon=True).start()
        return problems

    def _begin(self) -> None:
        self.stop()
        self.cancel.clear()
        self.text, self.url, self.processes = "", "", []

    def start(self, folder: Path, parts: list[Part], page: str = "") -> None:
        """Start in the background. `page` is a plain web page that goes with the servers."""
        self._begin()
        self.url, self.busy = page, True

        def work() -> None:
            try:
                if self._start(folder, parts, False):
                    self.add("\nSomething failed. Press Fix error.\n")
            finally:
                self.busy = False
                if self.cancel.is_set():  # Stop was pressed while something was starting.
                    self._kill_all()

        Thread(target=work, name="friday-app", daemon=True).start()

    def test(self, folder: Path, parts: list[Part], wait: float = 12) -> list[str]:
        """Install, build and start, watch for a crash, then stop."""
        self._begin()
        try:
            problems = self._start(folder, parts, True)
            end = monotonic() + wait
            while monotonic() < end and any(p.poll() is None for _, p in self.processes):
                sleep(.2)
            for part, process in self.processes:
                if process.poll() not in (None, 0):
                    problems.append(f"{part.name} crashed")
            return [f"{problem}:\n{self.text[-2000:]}" for problem in problems]
        finally:
            self.stop()

    def _kill_all(self) -> None:
        for _, process in self.processes:
            if process.poll() is None:
                kill(process)

    def stop(self) -> None:
        self.cancel.set()
        self._kill_all()


def kill(process: subprocess.Popen) -> None:
    """End a program and everything it started."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, creationflags=0x08000000)
        else:
            os.killpg(process.pid, 9)
        process.wait(5)
    except (OSError, subprocess.TimeoutExpired):
        process.kill()
