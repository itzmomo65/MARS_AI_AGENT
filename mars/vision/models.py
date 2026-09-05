"""Ephemeral image and structured vision models."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class VisionPermission(StrEnum):
    DISABLED = "disabled"
    ALLOWED = "allowed"


@dataclass(frozen=True)
class ImageFrame:
    data: bytes
    format: str
    width: int
    height: int


@dataclass(frozen=True)
class VisionRequest:
    image: ImageFrame
    prompt: str = "Describe the visible content."


@dataclass(frozen=True)
class VisionResult:
    success: bool
    summary: str = ""
    detected_text: tuple[str, ...] = ()
    detected_elements: tuple[dict[str, Any], ...] = ()
    confidence: float | None = None
    warnings: tuple[str, ...] = ()
    provider: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
