"""Every app in the Windows Start menu, so none has to be listed by hand."""

from difflib import get_close_matches
import json
import re
import subprocess
import sys

_cache: dict[str, str] = {}
ALIASES = {"github": "github desktop", "git hub": "github desktop", "camera": "camera", "vs code": "visual studio code",
           "vscode": "visual studio code", "chrome": "google chrome", "edge": "microsoft edge", "word": "word"}


def installed() -> dict[str, str]:
    """Map lower-case app name to its Windows AppID."""
    if _cache or sys.platform != "win32":
        return _cache
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
        rows = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return _cache
    for row in rows if isinstance(rows, list) else [rows]:
        name = str(row.get("Name", "")).casefold()
        if name and not re.search(r"uninstall|readme|help\b", name):
            _cache[name] = str(row.get("AppID", ""))
    return _cache


def find(name: str, apps: dict[str, str]) -> str | None:
    """Best installed app for a spoken name, or None."""
    for wanted in (name, ALIASES.get(name, name)):
        if wanted in apps:
            return wanted
    wanted = ALIASES.get(name, name)
    words = [a for a in apps if re.search(rf"\b{re.escape(wanted)}\b", a)]
    if words:
        return min(words, key=len)
    close = get_close_matches(wanted, list(apps), n=1, cutoff=0.82)
    return close[0] if close else None


def launch(app_id: str) -> None:
    subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])
