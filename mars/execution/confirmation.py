"""Reusable confirmation callback helpers."""

from typing import Any

from mars.models import ToolCallRequest


def deny_confirmation(call: ToolCallRequest, details: dict[str, Any]) -> bool:
    """Default non-interactive policy: model requests are never confirmation."""
    return False
