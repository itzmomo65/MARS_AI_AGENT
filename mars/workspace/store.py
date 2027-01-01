"""Projects and memory on disk, so work can be resumed at any time."""

from datetime import datetime
import difflib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
from threading import RLock

MAX_FILES, MAX_FILE_BYTES = 300, 600_000
META = ".mars"
SKIP = {META, "__pycache__", "node_modules", ".git", ".venv", "venv", "dist", ".next", ".vite", "target", ".pio"}
LOCKS = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "Cargo.lock"}


def slug(name: str) -> str:
    return "-".join(re.findall(r"[a-z0-9]+", name.casefold())[:6])[:48] or "project"


def private(name: str) -> bool:
    """A file whose words never go to a model: it may hold passwords."""
    last = name.rsplit("/", 1)[-1].casefold()
    return (last == ".env" or last.startswith(".env.")) and not last.endswith((".example", ".sample"))


def shareable(files: dict[str, str]) -> dict[str, str]:
    return {name: content for name, content in files.items() if not private(name) and name.rsplit("/", 1)[-1] not in LOCKS}


def safe_name(name: str) -> str:
    """A relative file path inside a project, or an error."""
    path = PurePosixPath(name.strip().replace("\\", "/"))
    reserved = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?")
    if (not path.parts or path.is_absolute() or any(part.lower() in SKIP or part == ".." or ":" in part or part.endswith((" ", "."))
                                                    or reserved.fullmatch(part) for part in path.parts)):
        raise ValueError(f"Unsafe file name: {name}")
    return path.as_posix()


class Store:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.projects = root / "projects"
        self.skills = root / "skills"
        self.lock = RLock()  # Windows cannot replace a file while another thread is reading it.

    # -- projects -------------------------------------------------------------
    def list(self) -> list[dict]:
        found = [self.meta(p.parent.parent.name) for p in self.projects.glob(f"*/{META}/project.json")]
        return sorted(found, key=lambda m: m["updated"], reverse=True)

    def create(self, name: str) -> str:
        base, ident, number = slug(name), slug(name), 2
        while (self.projects / ident).exists():
            ident, number = f"{base}-{number}", number + 1
        (self.projects / ident / META).mkdir(parents=True)
        self.save_meta({"id": ident, "name": name.strip()[:80] or ident, "chat": [], "updated": ""})
        return ident

    def folder(self, ident: str) -> Path:
        path = self.projects / ident
        if ident != slug(ident) and not re.fullmatch(r"[a-z0-9-]{1,60}", ident or ""):
            raise ValueError("Unknown project")
        if not (path / META / "project.json").is_file():
            raise ValueError("Unknown project")
        return path

    def meta(self, ident: str) -> dict:
        with self.lock:
            return json.loads((self.folder(ident) / META / "project.json").read_text(encoding="utf-8"))

    def save_meta(self, meta: dict) -> None:
        meta["updated"] = datetime.now().isoformat(timespec="microseconds")
        target = self.projects / meta["id"] / META / "project.json"
        temporary = target.with_suffix(".tmp")
        with self.lock:
            temporary.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
            temporary.replace(target)  # A crash must never leave half a project file.

    def say(self, ident: str, who: str, text: str) -> None:
        meta = self.meta(ident)
        meta["chat"] = (meta["chat"] + [{"who": who, "text": text[:6000]}])[-200:]
        self.save_meta(meta)

    # -- files ----------------------------------------------------------------
    def files(self, ident: str) -> dict[str, str]:
        folder, out = self.folder(ident), {}
        found = []
        for current, folders, names in os.walk(folder):  # Never step into installed packages: there are thousands.
            folders[:] = [f for f in folders if f not in SKIP]
            found += [Path(current) / name for name in names]
        for path in sorted(found):
            relative = path.relative_to(folder)
            try:
                if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES or path.suffix.lower() == ".stl":
                    continue
                out[relative.as_posix()] = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if len(out) >= MAX_FILES:
                break
        return out

    def write(self, ident: str, files: dict[str, str]) -> None:
        folder = self.folder(ident).resolve()
        if len(files) > MAX_FILES:
            raise ValueError("Too many files at once")
        planned = []
        for name, content in files.items():
            target = (folder / safe_name(name)).resolve()
            if folder not in target.parents or len(content.encode("utf-8")) > MAX_FILE_BYTES:
                raise ValueError(f"Refused to write {name}")
            planned.append((target, content))
        for target, content in planned:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

    # -- undo -----------------------------------------------------------------
    def snapshot(self, ident: str) -> None:
        history = self.folder(ident) / META / "undo"
        numbers = sorted(int(p.stem) for p in history.glob("*.json"))
        history.mkdir(exist_ok=True)
        target = history / f"{(numbers[-1] + 1) if numbers else 1}.json"
        temporary = target.with_suffix(".tmp")
        with self.lock:  # The page reads this while the agents write it.
            temporary.write_text(json.dumps(self.files(ident)), encoding="utf-8")
            temporary.replace(target)
        for old in numbers[:-19]:
            (history / f"{old}.json").unlink(missing_ok=True)

    def undo(self, ident: str) -> bool:
        history = self.folder(ident) / META / "undo"
        saved = sorted(history.glob("*.json"), key=lambda p: int(p.stem))
        if not saved:
            return False
        before = json.loads(saved[-1].read_text(encoding="utf-8"))
        for name in self.files(ident):
            if name not in before:
                path = self.folder(ident).resolve() / name
                path.unlink(missing_ok=True)
                self.prune(ident, path.parent)
        self.write(ident, before)
        saved[-1].unlink()
        return True

    # -- memory: facts about the owner, lessons from mistakes, skills ----------
    def notes(self, kind: str) -> list[str]:
        try:
            text = (self.root / f"{kind}.md").read_text(encoding="utf-8")
        except OSError:
            return []
        return [line[2:] for line in text.splitlines() if line.startswith("- ")]

    def note(self, kind: str, text: str) -> None:
        text = " ".join(text.split()).lstrip("- ")[:300]
        limit = 30 if kind == "lessons" else 60
        kept = [line for line in self.notes(kind) if line.casefold() != text.casefold()][-(limit - 1):]
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / f"{kind}.md").write_text("".join(f"- {line}\n" for line in kept + [text]), encoding="utf-8")

    def skill_names(self) -> list[str]:
        return sorted(p.parent.name for p in self.skills.glob("*/skill.json"))

    def save_skill(self, ident: str, name: str) -> str:
        meta, files = self.meta(ident), shareable(self.files(ident))
        if not files:
            raise ValueError("Build something first, then save it as a skill")
        skill = slug(name or meta["name"])
        folder = self.skills / skill
        if (folder / "SKILL.md").is_file():
            raise ValueError("An imported skill already has that name")
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        asked = " ".join(entry["text"] for entry in meta["chat"] if entry["who"] == "you")[:600]
        (folder / "skill.json").write_text(json.dumps({"name": skill, "about": f"{name} {meta['name']} {asked}", "files": files}), encoding="utf-8")
        return skill

    def import_skill(self, name: str, guide: str) -> str:
        """Add a SKILL.md playbook. It is text for the agents to read, never code that runs by itself."""
        title = re.search(r"^name:\s*(.+)$", guide, re.M)
        skill = slug(title[1] if title else re.sub(r"(?i)\.md$|^skill$", "", name) or "imported")
        if not guide.strip() or len(guide) > 100_000:
            raise ValueError("Choose a SKILL.md file under 100 KB")
        folder = self.skills / skill
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(guide, encoding="utf-8")
        (folder / "skill.json").write_text(json.dumps({"name": skill, "about": f"{skill} {guide[:800]}", "files": {}, "guide": guide[:20_000]}), encoding="utf-8")
        return skill

    def skill(self, name: str) -> dict | None:
        try:
            return json.loads((self.skills / name / "skill.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def before(self, ident: str) -> dict[str, str] | None:
        """The files as they were before the last request or edit."""
        with self.lock:
            saved = sorted((self.folder(ident) / META / "undo").glob("*.json"), key=lambda p: int(p.stem))
            return json.loads(saved[-1].read_text(encoding="utf-8")) if saved else None

    def rows(self, ident: str, name: str) -> list[list[str]]:
        """A whole file, each line marked as unchanged, added or removed."""
        now = self.files(ident).get(name, "").splitlines()
        saved = self.before(ident)
        old = now if saved is None else saved.get(name, "").splitlines()
        rows = []
        for tag, a, b, c, d in difflib.SequenceMatcher(None, old, now, autojunk=False).get_opcodes():
            if tag == "equal":
                rows += [[" ", line] for line in now[c:d]]
            else:
                rows += [["-", line] for line in old[a:b]] + [["+", line] for line in now[c:d]]
        return rows

    def rename(self, ident: str, old: str, new: str) -> None:
        """Move one file or folder inside a project. It never writes over another."""
        folder = self.folder(ident).resolve()
        source, target = (folder / safe_name(old)).resolve(), (folder / safe_name(new)).resolve()
        if folder not in source.parents or folder not in target.parents or not source.exists():
            raise ValueError(f"No such file: {old}")
        if target.exists() and not (source.name.casefold() == target.name.casefold() and source.parent == target.parent):
            raise ValueError(f"{new} is already there")
        if source in target.parents:
            raise ValueError("A folder can't go inside itself")
        target.parent.mkdir(parents=True, exist_ok=True)
        source.rename(target)
        self.prune(ident, source.parent)

    def prune(self, ident: str, path: Path) -> None:
        """Remove folders that were left empty."""
        root = self.folder(ident).resolve()
        while root in path.parents and path.is_dir() and not any(path.iterdir()):
            path.rmdir()
            path = path.parent

    def remove(self, ident: str, name: str) -> None:
        if name not in self.files(ident):
            raise ValueError("No such file")
        (self.folder(ident) / name).unlink()

    # -- the activity feed ------------------------------------------------------
    def steps(self, ident: str) -> list[dict]:
        try:
            with self.lock:
                return json.loads((self.folder(ident) / META / "steps.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def save_steps(self, ident: str, steps: list[dict]) -> None:
        target = self.folder(ident) / META / "steps.json"
        temporary = target.with_suffix(".tmp")
        with self.lock:
            temporary.write_text(json.dumps(steps[-120:], ensure_ascii=False), encoding="utf-8")
            temporary.replace(target)

    def diff(self, ident: str) -> str:
        """What the last request changed."""
        before = self.before(ident)
        if before is None:
            return ""
        after = self.files(ident)
        lines = []
        for name in sorted(set(before) | set(after)):
            lines += difflib.unified_diff(before.get(name, "").splitlines(), after.get(name, "").splitlines(),
                                          f"before/{name}", f"after/{name}", lineterm="")
        return "\n".join(lines)[:30_000]

    def matching_skill(self, request: str) -> dict | None:
        ignore = {"make", "build", "create", "with", "that", "this", "please", "want", "from", "app", "the", "and", "for",
                  "new", "page", "website", "program", "tool", "simple", "add", "change", "game"}
        def keywords(text: str) -> set[str]:
            return set(re.findall(r"[a-z]{3,}", re.sub(r"\bto[- ]do\b", "todo", text.casefold()))) - ignore

        words = keywords(request)
        best, score = None, 0
        for name in self.skill_names():
            try:
                skill = json.loads((self.skills / name / "skill.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            shared = len(words & keywords(skill["about"]))
            if shared > score:
                best, score = skill, shared
        return best
