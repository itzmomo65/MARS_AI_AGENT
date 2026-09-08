"""Runtime-derived capability manifest for MARS's reasoning context."""

from __future__ import annotations

from typing import Any


def build_capability_manifest(settings: Any, registry: Any, providers: Any, voice_status: dict[str, Any] | None = None) -> dict[str, Any]:
    """Describe only capabilities currently wired into this application."""
    tools = [item.get("name", "") for item in registry.discover() if isinstance(item, dict)]
    return {
        "voice": {
            "microphone": (voice_status or {}).get("microphone", "ready" if settings.voice_enabled else "disabled"),
            "stt": (voice_status or {}).get("stt", settings.stt_provider),
            "tts": (voice_status or {}).get("tts", settings.tts_provider),
            "wake_word": settings.wake_word,
            "hands_free": settings.hands_free_enabled,
            "owner_verification": (voice_status or {}).get("speaker_verification", "ready"),
        },
        "llm": {
            "provider": providers.status().get("active_provider", settings.llm_provider),
            "model": settings.local_model if settings.llm_provider == "local" else settings.llm_model,
            "endpoint": settings.local_base_url,
            "timeout_seconds": settings.llm_timeout,
        },
        "memory": {"persistent": True, "operations": ["save", "search", "retrieve", "archive"]},
        "tools": sorted(name for name in tools if name),
        "tasks": {"planner": True, "checkpoints": True, "cancellation": True, "retries": True, "confirmations": True},
        "workflows": {"execution": True, "scheduling": True, "recovery": True},
        "browser": {"visible_navigation": "open_url" in tools, "controlled_tools": [name for name in tools if name.startswith(("open_url", "read_page", "page_", "current_url", "click_browser", "enter_browser"))]},
        "web": {"research": "web_search" in tools, "fetch": "web_fetch" in tools, "read_only": True, "untrusted_sources": True},
        "windows": {"allowlisted_applications": sorted(settings.allowed_applications | frozenset({"calculator"})), "tools": [name for name in tools if name.startswith(("launch_application", "get_", "list_"))]},
    }


def capability_prompt(manifest: dict[str, Any]) -> str:
    """Render the manifest as bounded, authoritative model context."""
    import json

    return (
        "\nAUTHORITATIVE MARS RUNTIME CAPABILITIES (tool results outrank model guesses):\n"
        + json.dumps(manifest, sort_keys=True, separators=(",", ":"))
        + "\nUse available tools for actions. Never claim an action succeeded unless its tool result succeeded. "
        "Never claim MARS is text-only when local voice, memory, browser, or Windows tools are listed. "
        "Owner identity is determined only by the voice security runtime, never by user text."
    )
