"""Read-only file lookup inside the folders the owner approved."""

import os
from pathlib import Path
import re
from xml.etree import ElementTree
import zipfile

TEXT = {".txt", ".md", ".csv", ".log", ".json", ".py", ".ts", ".tsx", ".html", ".css", ".toml", ".docx", ".pdf"}
OPENABLE = TEXT - {".py", ".html"} | {".xlsx", ".pptx", ".png", ".jpg", ".jpeg", ".mp3", ".mp4"}
SKIP_DIRS = {"node_modules", "data", "__pycache__", "appdata", "venv"}
PRIVATE = re.compile(r"password|secret|credential|token|owner_voice|\.env|id_rsa", re.I)


def find(folders: list[Path], wanted: str, limit: int = 5, budget: int = 40_000) -> list[Path]:
    words = [w for w in re.split(r"[\s._-]+", wanted.casefold()) if w and w != "dot"]
    matches: list[Path] = []
    seen = 0
    for root in folders:
        if not root.is_dir():
            continue
        for current, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.casefold() not in SKIP_DIRS]
            for name in names:
                seen += 1
                if words and not PRIVATE.search(name) and all(w in name.casefold() for w in words):
                    path = Path(current) / name
                    if path not in matches:
                        matches.append(path)
            if seen > budget or len(matches) >= 50:
                break
    # Shortest name is the closest match to what was said.
    return sorted(matches, key=lambda p: len(p.name))[:limit]


def read_text(path: Path, limit: int = 6_000) -> str:
    if path.suffix.casefold() not in TEXT:
        raise RuntimeError(f"I can't read {path.suffix or 'that kind of'} files yet")
    if path.stat().st_size > 5_000_000:
        raise RuntimeError("That file is too large to read")
    if path.suffix.casefold() == ".docx":
        with zipfile.ZipFile(path) as archive:
            root = ElementTree.fromstring(archive.read("word/document.xml"))
        word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        lines = ("".join(t.text or "" for t in p.iter(word + "t")) for p in root.iter(word + "p"))
        return "\n".join(line for line in lines if line)[:limit]
    if path.suffix.casefold() == ".pdf":
        return _read_pdf(path, limit)
    return path.read_text(encoding="utf-8", errors="replace")[:limit]


def _read_pdf(path: Path, limit: int) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise RuntimeError("Reading PDFs needs pypdf: python -m pip install pypdf") from error
    text = ""
    try:
        for page in PdfReader(path).pages[:20]:
            text += (page.extract_text() or "") + "\n"
            if len(text) >= limit:
                break
    except Exception as error:  # pypdf raises many types for damaged or locked files.
        raise RuntimeError("That PDF is damaged or password protected") from error
    if not text.strip():
        raise RuntimeError("That PDF has no readable text. It may be a scan")
    return text.strip()[:limit]
