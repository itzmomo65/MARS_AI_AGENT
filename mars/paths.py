"""Centralized persistent-path policy for development and frozen desktop runs."""

from __future__ import annotations

import os
import json
from pathlib import Path
import sys


def is_packaged_runtime() -> bool:
    """Whether this process is running from a frozen application bundle."""
    return bool(getattr(sys, "frozen", False))


def application_data_dir() -> Path:
    """Return MARS's default persistent data directory.

    Development keeps the established project-relative ``data`` directory so
    tests and source runs do not unexpectedly write to a real user profile.
    Frozen Windows builds use a per-user location independent of the launch
    directory, executable path, and PyInstaller extraction directory.
    """
    if not is_packaged_runtime():
        return Path("data")
    local_app_data = os.getenv("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "MARS" / "data"
    # A frozen desktop application must still avoid the current directory when
    # LOCALAPPDATA is unavailable (for example in a constrained test shell).
    return Path.home() / "AppData" / "Local" / "MARS" / "data"


def configured_data_dir(value: str | None) -> Path:
    """Resolve an explicit data override without reintroducing CWD coupling.

    Absolute overrides retain their documented behavior.  Relative overrides
    are kept relative in development for compatibility, but are anchored below
    the MARS user-data directory in a frozen application.
    """
    if not value:
        return application_data_dir()
    candidate = Path(value).expanduser()
    if candidate.is_absolute() or not is_packaged_runtime():
        return candidate
    return application_data_dir().parent / candidate


def runtime_configuration_path() -> Path:
    """Return the non-secret, per-user packaged desktop configuration path."""
    return application_data_dir().parent / "settings.json"


_PACKAGED_DEFAULTS: dict[str, object] = {
    "local_model": "qwen3.5:9b",
    "local_base_url": "http://localhost:11434/v1",
    "llm_timeout": 180.0,
    "voice_enabled": True,
    "hands_free_enabled": True,
    "wake_word": "ARISE",
    "stt_provider": "local",
    "stt_model": "large-v3-turbo",
    "tts_provider": "piper",
    "tts_voice": "en_US-lessac-medium",
    # Keep the lightweight verifier as the safe default for packaged startup;
    # ECAPA is opt-in after local model validation and owner re-enrollment.
    "speaker_model": "legacy",
}
_PACKAGED_CONFIG_KEYS = frozenset((*_PACKAGED_DEFAULTS, "voice_microphone_device"))


def packaged_runtime_configuration() -> dict[str, object]:
    """Load or create the safe packaged-desktop runtime configuration.

    This intentionally contains only local, non-secret options. API keys and
    OpenAI credentials continue to be environment-only and are never read
    from or written to the Windows Startup launcher or this file.
    """
    if not is_packaged_runtime():
        return {}
    path = runtime_configuration_path()
    values = dict(_PACKAGED_DEFAULTS)
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            values.update({key: loaded[key] for key in _PACKAGED_CONFIG_KEYS if key in loaded})
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    # Keep an existing user choice intact while materializing defaults for a
    # first packaged launch. The format stays human-readable and non-secret.
    path.write_text(json.dumps(values, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return values
