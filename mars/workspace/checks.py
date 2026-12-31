"""Look for real errors without running the generated program."""

import json
import posixpath
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def parse_files(reply: str) -> dict[str, str]:
    """Read '=== FILE: name ===' ... '=== END ===' blocks."""
    found = {}
    for match in re.finditer(r"^=== FILE: (.+?) ===[ \t]*\r?\n(.*?)\r?\n=== END ===[ \t]*$", reply, re.S | re.M):
        content = match[2]
        fenced = re.fullmatch(r"\s*```[\w+-]*\r?\n(.*?)\r?\n```\s*", content, re.S)
        found[match[1].strip().strip("`")] = (fenced[1] if fenced else content).rstrip() + "\n"
    return found


_OP = re.compile(r"^=== (FILE|EDIT): (.+?) ===[ \t]*\r?\n(.*?)\r?\n=== END ===[ \t]*$"
                 r"|^=== (DELETE|RENAME): (.+?) ===[ \t]*$", re.S | re.M)
_PATCH = re.compile(r"^<{5,} ?SEARCH[ \t]*\r?\n(.*?)^={5,}[ \t]*\r?\n(.*?)^>{5,} ?REPLACE[ \t]*$", re.S | re.M)


def parse_ops(reply: str) -> list[tuple]:
    """Everything the coder asked for, in order: write, edit, delete and rename."""
    ops = []
    for match in _OP.finditer(reply):
        kind = match[1] or match[4]
        name = (match[2] or match[5]).strip().strip("`")
        if kind == "FILE":
            ops.append(("write", name, parse_files(match[0])[name]))
        elif kind == "EDIT":
            pairs = [(old.replace("\r\n", "\n"), new.replace("\r\n", "\n")) for old, new in _PATCH.findall(match[3] + "\n")]
            ops.append(("edit", name, pairs))
        elif kind == "DELETE":
            ops.append(("delete", name, None))
        elif "->" in name:
            old, new = (part.strip().strip("`") for part in name.split("->", 1))
            ops.append(("rename", old, new))
    return ops


def patch(content: str, pairs: list[tuple[str, str]]) -> str | None:
    """Change only the lines named. None when a piece can't be found exactly once."""
    if not pairs:
        return None
    for old, new in pairs:
        if old.strip() and content.count(old) == 1:
            content = content.replace(old, new)
            continue
        # Models often get spaces wrong, so compare the lines without them.
        lines, wanted = content.split("\n"), [line.strip() for line in old.rstrip("\n").split("\n")]
        bare = [line.strip() for line in lines]
        found = [i for i in range(len(bare) - len(wanted) + 1) if bare[i:i + len(wanted)] == wanted]
        if not old.strip() or len(found) != 1:
            return None
        lines[found[0]:found[0] + len(wanted)] = new.rstrip("\n").split("\n") if new else []
        content = "\n".join(lines)
    return content


def _javascript(source: str, label: str) -> list[str]:
    node = shutil.which("node")
    if not node:
        return []
    suffix = ".mjs" if re.search(r"^\s*(import|export)\b", source, re.M) else ".cjs"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / f"check{suffix}"
        path.write_text(source, encoding="utf-8")
        try:
            done = subprocess.run([node, "--check", str(path)], capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return []
    if done.returncode == 0:
        return []
    detail = " ".join(line.strip() for line in done.stderr.splitlines() if line.strip() and not line.startswith(("    at", "Node.js")))
    return [f"{label}: {detail.replace(str(path), label)[:400]}"]


def check(files: dict[str, str]) -> list[str]:
    problems = []
    packaged = any(name.rsplit("/", 1)[-1] == "package.json" for name in files)  # A build tool reads these.
    for name, content in files.items():
        lower = name.casefold()
        if lower.endswith(".py"):
            try:
                compile(content, name, "exec")
            except (SyntaxError, ValueError) as error:
                problems.append(f"{name} line {getattr(error, 'lineno', '?')}: {getattr(error, 'msg', error)}")
        elif lower.endswith(".json"):
            try:
                json.loads(content)
            except ValueError as error:
                problems.append(f"{name}: {error}")
        elif lower.endswith((".js", ".mjs")) and not (packaged and re.search(r"(?:return|=>)\s*\(?\s*<[A-Za-z>]", content)):
            problems += _javascript(content, name)
        elif lower.endswith((".html", ".htm")):
            for attributes, script in re.findall(r"<script([^>]*)>(.*?)</script>", content, re.S | re.I):
                if script.strip() and "src=" not in attributes and not re.search(r"type=[\"'](?!module|text/javascript)", attributes):
                    problems += _javascript(script, name)
            folder = name.rsplit("/", 1)[0] + "/" if "/" in name else ""
            for reference in re.findall(r"<(?:script|link|img)\b[^>]*?\b(?:src|href)=[\"']([^\"'#?]+)", content, re.I):
                if not packaged and not re.match(r"(?:[a-z]+:|//|/|\{)", reference, re.I) and posixpath.normpath(folder + reference) not in files:
                    problems.append(f"{name} uses {reference}, which does not exist")
    return problems
