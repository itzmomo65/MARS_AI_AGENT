"""Bounded browser service separating safe reads from mutations."""

from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlparse

from mars.browser.models import BrowserPage, BrowserResult
from mars.browser.providers import BrowserProvider


class BrowserSecurityError(PermissionError):
    pass


@dataclass(frozen=True)
class BrowserLimits:
    max_navigation: int = 10
    max_clicks: int = 10
    max_text_entries: int = 10
    max_page_size: int = 1_000_000
    max_extracted_text: int = 20_000
    max_operation_seconds: float = 30.0


class BrowserService:
    def __init__(self, provider: BrowserProvider, limits: BrowserLimits | None = None) -> None:
        self.provider = provider
        self.limits = limits or BrowserLimits()
        self._navigation = 0
        self._clicks = 0
        self._text_entries = 0

    def open(self, url: str) -> BrowserPage:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise BrowserSecurityError("Only HTTP and HTTPS URLs are allowed")
        self._navigation += 1
        self._check_limit(self._navigation, self.limits.max_navigation, "navigation")
        return self._bounded(lambda: self.provider.open(url))

    def read_page(self) -> BrowserResult:
        page = self._current()
        text = page.visible_text[: self.limits.max_extracted_text]
        warnings = list(page.warnings)
        if len(page.visible_text) > self.limits.max_extracted_text:
            warnings.append("Visible text was truncated")
        return BrowserResult(True, {"url": page.url, "title": page.title, "text": text, "warnings": warnings})

    def links(self) -> BrowserResult:
        page = self._current()
        return BrowserResult(True, {"links": page.links})

    def elements(self, element_type: str | None = None) -> BrowserResult:
        page = self._current()
        elements = page.elements if element_type is None else tuple(item for item in page.elements if item.element_type == element_type)
        return BrowserResult(True, {"elements": tuple(element.__dict__ for element in elements)})

    def title(self) -> str:
        return self._current().title

    def current_url(self) -> str:
        return self._current().url

    def back(self) -> BrowserPage:
        self._navigation += 1
        self._check_limit(self._navigation, self.limits.max_navigation, "navigation")
        return self._bounded(self.provider.back)

    def forward(self) -> BrowserPage:
        self._navigation += 1
        self._check_limit(self._navigation, self.limits.max_navigation, "navigation")
        return self._bounded(self.provider.forward)

    def click(self, identifier: str) -> BrowserResult:
        self._clicks += 1
        self._check_limit(self._clicks, self.limits.max_clicks, "click")
        return BrowserResult(True, self._bounded(lambda: self.provider.click(identifier)).__dict__)

    def enter_text(self, identifier: str, text: str) -> BrowserResult:
        self._text_entries += 1
        self._check_limit(self._text_entries, self.limits.max_text_entries, "text entry")
        if len(text) > self.limits.max_extracted_text:
            raise ValueError("Text input exceeds the browser limit")
        return BrowserResult(True, self._bounded(lambda: self.provider.enter_text(identifier, text)).__dict__)

    def close(self) -> None:
        close = getattr(self.provider, "close", None)
        if callable(close):
            self._bounded(close)
        if hasattr(self.provider, "current"):
            try:
                self.provider.current = None
            except (AttributeError, TypeError):
                pass

    def _current(self) -> BrowserPage:
        current = getattr(self.provider, "current", None)
        if current is None:
            raise ValueError("No browser page is open")
        return current

    @staticmethod
    def _check_limit(current: int, maximum: int, label: str) -> None:
        if current > maximum:
            raise BrowserSecurityError(f"Browser {label} limit reached")

    def _bounded(self, action):
        started = monotonic()
        result = action()
        if monotonic() - started > self.limits.max_operation_seconds:
            raise BrowserSecurityError("Browser operation time limit exceeded")
        if isinstance(result, BrowserPage) and len(result.visible_text) > self.limits.max_page_size:
            raise BrowserSecurityError("Browser page exceeds the configured size limit")
        return result
