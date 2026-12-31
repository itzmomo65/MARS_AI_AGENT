"""Open a finished web page in a hidden browser to catch errors and take a picture of it."""

import base64
from html import unescape
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

GUARD = ("<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline'; "
         "style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:\">"
         "<script>(()=>{const found=[],save=()=>document.documentElement.setAttribute('data-mars-errors',JSON.stringify(found));"
         "const add=m=>{if(found.length<8){found.push(String(m).slice(0,300));save()}};"
         "addEventListener('error',e=>add(e.message+' (line '+e.lineno+')'));addEventListener('unhandledrejection',e=>add(e.reason));"
         "const d={},s={getItem:k=>k in d?d[k]:null,setItem:(k,v)=>{d[k]=String(v)},removeItem:k=>{delete d[k]},clear:()=>{for(const k in d)delete d[k]}};"
         "try{Object.defineProperty(window,'localStorage',{value:s})}catch{}save()})()</script>")


def find() -> str | None:
    for name in ("msedge", "chrome", "google-chrome", "chromium"):
        if found := shutil.which(name):
            return found
    for root in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
        for tail in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
            if os.getenv(root) and (path := Path(os.environ[root]) / tail).is_file():
                return str(path)
    return None


def inline(files: dict[str, str]) -> str:
    """index.html with its own CSS and scripts put inside, behind the guard."""
    page = files["index.html"]

    def local(name: str) -> str | None:
        return files.get(name.removeprefix("./"))

    page = re.sub(r"<link\b[^>]*href=[\"']([^\"']+\.css)[\"'][^>]*>",
                  lambda m: f"<style>{local(m[1])}</style>" if local(m[1]) is not None else m[0], page, flags=re.I)

    def script(match: re.Match) -> str:
        source = local(match[2])
        if source is None:
            return match[0]
        closed = re.sub(r"</script", r"<\\/script", source, flags=re.I)
        return f"<script{match[1]}{match[3]}>{closed}</script>"

    page = re.sub(r"<script\b([^>]*?)\bsrc=[\"']([^\"']+)[\"']([^>]*)></script>", script, page, flags=re.I)
    return "<!doctype html>" + GUARD + re.sub(r"(?i)^\s*<!doctype[^>]*>", "", page)


def inspect(files: dict[str, str], executable: str | None = None) -> tuple[list[str], str | None, bool]:
    """Return (script errors, JPEG screenshot, whether the page was really tested)."""
    executable = executable or find()
    if not executable:
        return [], None, False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        page, shot = Path(folder) / "index.html", Path(folder) / "shot.png"
        page.write_text(inline(files), encoding="utf-8")
        base = [executable, "--headless", "--disable-gpu", "--no-first-run", f"--user-data-dir={Path(folder) / 'profile'}",
                "--host-resolver-rules=MAP * ~NOTFOUND", "--virtual-time-budget=3000", "--window-size=1100,800"]
        if getattr(os, "geteuid", lambda: 1)() == 0:
            base.append("--no-sandbox")
        try:
            done = subprocess.run([*base, "--dump-dom", page.as_uri()], capture_output=True, timeout=45)
        except (OSError, subprocess.TimeoutExpired):
            return [], None, False
        marker = re.search(r"<html[^>]*\bdata-mars-errors=\"([^\"]*)\"", done.stdout.decode("utf-8", errors="replace"))
        if not marker:
            return [], None, False
        try:
            errors = [f"index.html: {e}" for e in json.loads(unescape(marker[1]))]
        except ValueError:
            errors = []
        picture = None
        try:
            subprocess.run([*base, f"--screenshot={shot}", page.as_uri()], capture_output=True, timeout=45)
            from PIL import Image
            from io import BytesIO
            out = BytesIO()
            Image.open(shot).convert("RGB").save(out, "JPEG", quality=80)
            picture = base64.b64encode(out.getvalue()).decode("ascii")
        except (ImportError, OSError, subprocess.TimeoutExpired):
            pass
        return errors, picture, True
