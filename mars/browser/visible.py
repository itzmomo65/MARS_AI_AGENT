"""Visible default-browser adapter for explicit, user-requested navigation."""

from __future__ import annotations

import webbrowser

from mars.browser.models import BrowserPage


class VisibleBrowserProvider:
    """Open a public URL visibly; no browser automation is provided here."""

    name = "visible_system_browser"

    def __init__(self) -> None:
        self.current: BrowserPage | None = None

    def open(self, url: str) -> BrowserPage:
        if not webbrowser.open_new_tab(url):
            raise RuntimeError("Windows could not open the default browser")
        self.current = BrowserPage(url=url, title="Opened in default browser", visible_text="")
        return self.current

    def back(self) -> BrowserPage:
        raise RuntimeError("Back navigation is unavailable in the visible browser adapter")

    def forward(self) -> BrowserPage:
        raise RuntimeError("Forward navigation is unavailable in the visible browser adapter")

    def click(self, identifier: str) -> BrowserPage:
        raise RuntimeError("Browser automation is unavailable in the visible browser adapter")

    def enter_text(self, identifier: str, text: str) -> BrowserPage:
        raise RuntimeError("Browser automation is unavailable in the visible browser adapter")
