"""The FRIDAY desktop: a real Windows folder, shown with its own taskbar and library.

Everything lives in MARS-Desktop in the owner's user folder, so it can also be
opened in File Explorer. Nothing outside that folder is created, moved or deleted.
"""

from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
from threading import RLock
from time import monotonic, time

from mars.assistant import apps, briefing, desktop as windows, files, settings as owner_settings

AREAS = ("Projects", "Files", "Recycle Bin")
EDITABLE = {".txt", ".md", ".csv", ".log", ".json", ".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css",
            ".toml", ".yaml", ".yml", ".java", ".c", ".cpp", ".h", ".rs", ".sql", ".xml", ".svg", ""}
# Only these are handed to Windows to open: never anything that runs as a program.
VIEWABLE = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".pdf", ".docx", ".xlsx", ".pptx", ".mp3", ".mp4", ".wav", ".mkv"}
RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?")
MAX_TEXT = 600_000


def default_home() -> Path:
    return Path(os.getenv("MARS_DESKTOP") or Path.home() / "MARS-Desktop")


def clean_name(name: str) -> str:
    name = " ".join(str(name).split()).strip(". ")
    if not name or len(name) > 100 or re.search(r'[<>:"/\\|?*\x00-\x1f]', name) or RESERVED.fullmatch(name):
        raise ValueError("That name can't be used for a file")
    return name


class Desktop:
    def __init__(self, application, home: Path) -> None:
        self.app, self.home = application, home
        self.lock = RLock()
        self._undo: list[tuple[str, object]] = []  # How to take back the last changes.
        for area in AREAS:
            (home / area).mkdir(parents=True, exist_ok=True)
        self._weather = (0.0, "")
        self._gpu = (0.0, None)
        self._cpu = None

    # -- memory of what was done ------------------------------------------------
    def remember(self, what: str) -> None:
        line = f"- {datetime.now():%Y-%m-%d %H:%M} | {' '.join(what.split())[:200]}"
        try:
            with self.lock:
                path = self.home / "MEMORY.md"
                old = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
                path.write_text("\n".join((old + [line])[-2000:]) + "\n", encoding="utf-8")
        except OSError:
            pass  # A memory note must never stop the real work.

    def history(self, limit: int = 20) -> list[dict]:
        try:
            lines = (self.home / "MEMORY.md").read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        rows = [line[2:].split(" | ", 1) for line in lines if line.startswith("- ") and " | " in line]
        return [{"when": when, "what": what} for when, what in rows[-limit:]][::-1]

    def undoable(self, what: str, back) -> None:
        self._undo = (self._undo + [(what, back)])[-20:]

    def undo(self) -> str:
        if not self._undo:
            return "There is nothing to undo."
        what, back = self._undo.pop()
        kept = list(self._undo)
        back()
        self._undo = kept  # Undoing is not itself something to undo.
        self.remember(f"Undid: {what}")
        return f"Undid: {what}"

    # -- paths -------------------------------------------------------------------
    def path(self, relative: str, *, exists: bool = True) -> Path:
        parts = [p for p in str(relative).replace("\\", "/").split("/") if p]
        if not parts or parts[0] not in AREAS or any(p in {".", "..", ".mars", ".origin.json"} or ":" in p for p in parts):
            raise ValueError("That is outside the FRIDAY desktop")
        target = self.home.joinpath(*parts)
        resolved, root = target.resolve(), self.home.resolve()
        if root not in resolved.parents:
            raise ValueError("That is outside the FRIDAY desktop")
        if exists and not target.exists():
            raise ValueError("That file is no longer there")
        return target

    def relative(self, path: Path) -> str:
        return path.relative_to(self.home).as_posix()

    def projects(self) -> list[dict]:
        found = []
        for folder in (self.home / "Projects").iterdir():
            if not folder.is_dir():
                continue
            meta = _json(folder / ".mars" / "project.json", {})
            steps = _json(folder / ".mars" / "steps.json", [])
            inside = []
            for current, folders, names in os.walk(folder):
                folders[:] = [f for f in folders if f not in {".mars", "node_modules", ".venv", "__pycache__", "dist"}]
                inside += [Path(current) / name for name in names]
            said = [e["text"] for e in meta.get("chat", []) if e.get("who") == "friday"]
            found.append({"id": folder.name, "name": meta.get("name") or folder.name, "path": self.relative(folder),
                          "files": len(inside), "steps": len(steps),
                          "status": said[-1][:120] if said else "Not built yet",
                          "changed": max([p.stat().st_mtime for p in inside] + [folder.stat().st_mtime])})
        return sorted(found, key=lambda p: p["changed"], reverse=True)

    def find_project(self, wanted: str) -> dict | None:
        words = [w for w in re.findall(r"[a-z0-9]+", wanted.casefold().replace("to-do", "todo").replace("to do", "todo"))]
        for project in self.projects():
            name = f"{project['name']} {project['id']}".casefold().replace("to-do", "todo").replace("to do", "todo")
            if words and all(word in name for word in words):
                return project
        return None

    def list(self, relative: str) -> list[dict]:
        folder = self.path(relative)
        rows = []
        for path in folder.iterdir():
            if path.name in {".mars", ".origin.json", "__pycache__"}:
                continue
            info = path.stat()
            rows.append({"name": path.name, "path": self.relative(path), "folder": path.is_dir(),
                         "size": info.st_size, "changed": info.st_mtime})
        return sorted(rows, key=lambda r: (not r["folder"], r["name"].casefold()))

    def search(self, words: str) -> list[dict]:
        plain = lambda text: re.sub(r"[-_ ]", "", text.casefold())  # "todo" finds "to-do".
        wanted = [w for w in (plain(w) for w in words.split()) if w]
        found = []
        for area in ("Projects", "Files"):
            for current, folders, names in os.walk(self.home / area):
                folders[:] = [f for f in folders if f not in {".mars", "__pycache__", "node_modules"}]
                for name in folders + names:
                    if wanted and all(w in plain(name) for w in wanted):
                        path = Path(current) / name
                        found.append({"name": name, "path": self.relative(path), "folder": path.is_dir()})
                if len(found) >= 40:
                    return found[:40]
        return found

    # -- changing things ---------------------------------------------------------
    def _free(self, folder: Path, name: str) -> Path:
        target, stem, suffix, number = folder / name, Path(name).stem, Path(name).suffix, 2
        while target.exists():
            target, number = folder / f"{stem} ({number}){suffix}", number + 1
        return target

    def new(self, folder: str, name: str, is_folder: bool) -> str:
        parent = self.path(folder)
        if parent.parts[len(self.home.parts)] == "Recycle Bin" or not parent.is_dir():
            raise ValueError("Pick a folder in Projects or Files")
        target = self._free(parent, clean_name(name))
        if is_folder:
            target.mkdir()
        else:
            target.write_text("", encoding="utf-8")
        self.remember(f"Created {self.relative(target)}")
        self.undoable(f"new {target.name}", lambda made=self.relative(target): self.delete(made))
        return self.relative(target)

    def read(self, relative: str) -> str:
        path = self.path(relative)
        if path.suffix.casefold() not in EDITABLE or not path.is_file() or path.stat().st_size > MAX_TEXT:
            raise ValueError("I can't edit that here. Use Open in Windows")
        try:
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise ValueError("That is not a text file. Use Open in Windows") from error

    def write(self, relative: str, text: str) -> None:
        path = self.path(relative)
        self.read(relative)  # Only files that could be opened here may be replaced.
        if len(text.encode("utf-8")) > MAX_TEXT:
            raise ValueError("That file is too big")
        old = path.read_text(encoding="utf-8")
        path.write_text(text.replace("\r\n", "\n"), encoding="utf-8")
        self.undoable(f"save of {path.name}", lambda: path.write_text(old, encoding="utf-8"))
        self.remember(f"Saved {relative}")

    def _fixed(self, path: Path) -> bool:
        return path.parent == self.home

    def rename(self, relative: str, name: str) -> str:
        path = self.path(relative)
        if self._fixed(path):
            raise ValueError("Main folders keep their names")
        if path.parent == self.home / "Projects":
            return self._rename_project(path, name)
        target = path.with_name(clean_name(name))
        if target.exists():
            raise ValueError("Something already has that name")
        path.rename(target)
        self.undoable(f"rename of {path.name}", lambda: target.rename(path))
        self.remember(f"Renamed {relative} to {target.name}")
        return self.relative(target)

    def _rename_project(self, path: Path, name: str) -> str:
        """The folder and the name shown both change, so the project is easy to find."""
        name = clean_name(name)[:80]
        base = "-".join(re.findall(r"[a-z0-9]+", name.casefold())[:6])[:48] or "project"
        ident, number = base, 2
        while ident != path.name and (path.parent / ident).exists():
            ident, number = f"{base}-{number}", number + 1
        meta = _json(path / ".mars" / "project.json", None)
        if meta is None:
            raise ValueError("That folder is not a project")
        old_name, target = meta.get("name") or path.name, path.with_name(ident)
        if ident != path.name:
            path.rename(target)
        meta.update(id=ident, name=name)
        (target / ".mars" / "project.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        self.undoable(f"rename of {old_name}", lambda: self._rename_project(target, old_name))
        self.remember(f"Renamed project {old_name} to {name}")
        return self.relative(target)

    def move(self, relative: str, folder: str) -> str:
        path, parent = self.path(relative), self.path(folder)
        if self._fixed(path) or path.parent == self.home / "Projects" or not parent.is_dir() or parent == path or path in parent.parents:
            raise ValueError("That can't be moved there")
        if parent == self.home / "Recycle Bin":
            return self.delete(relative)
        target = self._free(parent, path.name)
        shutil.move(str(path), str(target))
        self.undoable(f"move of {path.name}", lambda: shutil.move(str(target), str(path)))
        self.remember(f"Moved {relative} to {folder}")
        return self.relative(target)

    def delete(self, relative: str) -> str:
        """Into the FRIDAY recycle bin, from where it can come back."""
        path = self.path(relative)
        if self._fixed(path) or path.parent == self.home / "Recycle Bin":
            raise ValueError("That can't be deleted")
        box = self._free(self.home / "Recycle Bin", f"{datetime.now():%Y%m%d-%H%M%S} {path.name}"[:120])
        box.mkdir()
        (box / ".origin.json").write_text(json.dumps({"from": self.relative(path)}), encoding="utf-8")
        shutil.move(str(path), str(box / path.name))
        self.remember(f"Deleted {relative} (in the recycle bin)")
        self.undoable(f"delete of {path.name}", lambda made=self.relative(box): self.restore(made))
        return self.relative(box)

    def restore(self, relative: str) -> str:
        box = self.path(relative)
        origin = _json(box / ".origin.json", {}).get("from")
        if box.parent != self.home / "Recycle Bin" or not origin:
            raise ValueError("Pick an item in the recycle bin itself")
        old = self.path(origin, exists=False)
        item = box / old.name
        if not item.exists():
            raise ValueError("That item is no longer there")
        old.parent.mkdir(parents=True, exist_ok=True)
        target = self._free(old.parent, old.name)
        shutil.move(str(item), str(target))
        shutil.rmtree(box, ignore_errors=True)
        self.remember(f"Restored {self.relative(target)}")
        return self.relative(target)

    def purge(self, relative: str) -> str:
        """Gone for good. Only the owner's click in the recycle bin gets here."""
        box = self.path(relative)
        if box.parent != self.home / "Recycle Bin":
            raise ValueError("Only items in the recycle bin can be deleted forever")
        held = next((p.name for p in box.iterdir() if p.name != ".origin.json"), box.name) if box.is_dir() else box.name
        _erase(box)
        self.remember(f"Deleted {held} forever")
        return held

    def empty_bin(self) -> int:
        items = list((self.home / "Recycle Bin").iterdir())
        for box in items:
            _erase(box)
        self.remember("Emptied the recycle bin")
        return len(items)

    def open_in_windows(self, relative: str) -> str:
        path = self.path(relative)
        if path.is_file() and path.suffix.casefold() not in VIEWABLE:
            path = path.parent  # Show code and programs in their folder; never run them.
        windows.open_document(path.resolve())
        return f"Opened {path.name} in Windows."

    # -- the taskbar and widgets -------------------------------------------------
    def settings(self) -> dict:
        try:
            return owner_settings.load(self.app.assistant.settings_path)
        except (RuntimeError, AttributeError):
            return owner_settings.DEFAULTS

    def app_list(self) -> dict:
        approved = self.settings()["apps"]
        return {"pinned": sorted(approved), "all": sorted(set(apps.installed()) | set(approved))[:600]}

    def launch(self, name: str) -> str:
        approved, installed = self.settings()["apps"], apps.installed()
        if name in approved:
            windows.launch(approved[name])
        elif name in installed:
            apps.launch(installed[name])
        else:
            raise ValueError("That app is not on the list")
        return f"Opening {name}."

    def system(self) -> dict:
        report = {"cpu": None, "ram": None, "battery": None, "charging": False, "gpu": None, "disk": None}
        try:
            usage = shutil.disk_usage(self.home)
            report["disk"] = round(100 * usage.used / usage.total)
        except OSError:
            pass
        if sys.platform != "win32":
            return report
        import ctypes
        from ctypes import wintypes

        class Memory(ctypes.Structure):
            _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [(f"v{i}", ctypes.c_ulonglong) for i in range(7)]

        class Power(ctypes.Structure):
            _fields_ = [("ac", ctypes.c_byte), ("flag", ctypes.c_byte), ("percent", ctypes.c_byte),
                        ("status", ctypes.c_byte), ("life", wintypes.DWORD), ("full", wintypes.DWORD)]

        kernel = ctypes.windll.kernel32
        memory, power = Memory(), Power()
        memory.length = ctypes.sizeof(memory)
        if kernel.GlobalMemoryStatusEx(ctypes.byref(memory)):
            report["ram"] = memory.load
        if kernel.GetSystemPowerStatus(ctypes.byref(power)) and 0 <= power.percent <= 100:
            report["battery"], report["charging"] = power.percent, power.ac == 1
        idle, kern, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if kernel.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user)):
            now = tuple((t.dwHighDateTime << 32) + t.dwLowDateTime for t in (idle, kern, user))
            if self._cpu:
                di, dk, du = (a - b for a, b in zip(now, self._cpu))
                if dk + du > 0:
                    report["cpu"] = max(0, min(100, round(100 * (dk + du - di) / (dk + du))))
            self._cpu = now
        if monotonic() - self._gpu[0] > 8:
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=4, creationflags=0x08000000)
                self._gpu = (monotonic(), int(out.stdout.split()[0]))
            except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
                self._gpu = (monotonic(), None)
        report["gpu"] = self._gpu[1]
        return report

    def weather(self) -> str:
        if monotonic() - self._weather[0] > 1800 or not self._weather[0]:
            city = self.settings().get("city", "")
            text = "Add your city in mars-settings.json"
            if city:
                try:
                    text = briefing.weather(city)
                except Exception:
                    text = "Weather is not available right now"
            self._weather = (monotonic(), text)
        return self._weather[1]

    def home_state(self) -> dict:
        reminders = self.app.assistant.reminders.pending()
        return {"folder": str(self.home), "projects": self.projects(), "history": self.history(8),
                "reminders": [{"when": due.isoformat(timespec="minutes"), "what": what} for due, what in reminders],
                "system": self.system(), "now": time()}

    # -- requests from the page --------------------------------------------------
    def api(self, body: dict) -> dict:
        do = str(body.get("do", ""))
        path, name = str(body.get("path", "")), str(body.get("name", ""))
        if do == "home":
            return self.home_state()
        if do == "list":
            return {"path": path, "rows": self.list(path)}
        if do == "search":
            return {"rows": self.search(name)}
        if do == "read":
            return {"path": path, "text": self.read(path)}
        if do == "write":
            self.write(path, str(body.get("text", "")))
        elif do == "new":
            return {"path": self.new(path, name, bool(body.get("folder")))}
        elif do == "rename":
            return {"path": self.rename(path, name)}
        elif do == "move":
            return {"path": self.move(path, str(body.get("to", "")))}
        elif do == "delete":
            return {"path": self.delete(path)}
        elif do == "undo":
            return {"message": self.undo()}
        elif do == "restore":
            return {"path": self.restore(path)}
        elif do == "purge":
            return {"message": self.purge(path)}
        elif do == "empty_bin":
            return {"count": self.empty_bin()}
        elif do == "windows":
            return {"message": self.open_in_windows(path)}
        elif do == "apps":
            return self.app_list()
        elif do == "launch":
            return {"message": self.launch(name)}
        elif do == "volume" and name in {"up", "down", "mute"}:
            windows.volume(name)
        elif do == "network":
            windows.launch("ms-settings:network")
        elif do == "weather":
            return {"weather": self.weather()}
        elif do == "remind":
            due = datetime.fromisoformat(str(body.get("when", "")))
            if not name.strip() or due <= datetime.now():
                raise ValueError("Give the reminder words and a time in the future")
            self.app.assistant.reminders.add(due, name.strip()[:200])
            self.remember(f"Reminder set: {name.strip()}")
        else:
            raise ValueError("Unknown desktop action")
        return {"ok": True}


def _erase(path: Path) -> None:
    def unlock(remove, name, _error) -> None:  # Windows keeps some files read-only, such as Git's.
        os.chmod(name, stat.S_IWRITE)
        remove(name)

    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, onerror=unlock)
    else:
        path.unlink(missing_ok=True)


def _json(path: Path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def adopt(old: Path, home: Path) -> None:
    """Copy projects made before the desktop existed. The originals are left where they were."""
    if not old.is_dir():
        return
    # Each project is copied once, so one you delete later does not come back.
    marker = home / ".adopted"
    try:
        taken = set(marker.read_text(encoding="utf-8").splitlines())
    except OSError:
        taken = set()
    if "done" in taken and any((home / "Projects").iterdir()):
        return  # An earlier version already copied everything.
    for project in old.iterdir():
        target = home / "Projects" / project.name
        if project.is_dir() and project.name not in taken:
            if not target.exists():
                shutil.copytree(project, target)
            taken.add(project.name)
    marker.write_text("\n".join(sorted(taken - {"done"})), encoding="utf-8")
