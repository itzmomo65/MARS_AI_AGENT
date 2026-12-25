"""Controlled browser provider boundary."""

from mars.browser.models import BrowserElement, BrowserPage, BrowserResult
from mars.browser.providers import BrowserProvider, MockBrowserProvider
from mars.browser.service import BrowserLimits, BrowserService, BrowserSecurityError
from mars.browser.tools import register_browser_tools
from mars.browser.real import BrowserConfigurationError, PlaywrightBrowserProvider
from mars.browser.visible import VisibleBrowserProvider

__all__ = [
    "BrowserElement", "BrowserLimits", "BrowserPage", "BrowserProvider",
    "BrowserResult", "BrowserSecurityError", "BrowserService",
    "MockBrowserProvider", "VisibleBrowserProvider", "register_browser_tools", "BrowserConfigurationError", "PlaywrightBrowserProvider",
]
