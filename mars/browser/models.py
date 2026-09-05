"""Structured browser data models."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class BrowserElement:
    identifier: str
    element_type: str
    text: str = ""
    enabled: bool = True


@dataclass(frozen=True)
class BrowserPage:
    url: str
    title: str
    visible_text: str
    links: tuple[str, ...] = ()
    elements: tuple[BrowserElement, ...] = ()
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class BrowserResult:
    success: bool
    data: Any = None
    error: str | None = None
    untrusted: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)
