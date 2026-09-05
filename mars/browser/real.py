"""Optional Playwright browser adapter behind BrowserProvider."""

from mars.browser.models import BrowserElement, BrowserPage


class BrowserConfigurationError(RuntimeError):
    pass


class PlaywrightBrowserProvider:
    name = "playwright"

    def __init__(self, *, headless: bool = True, timeout_ms: int = 30_000) -> None:
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as error:
            raise BrowserConfigurationError("Playwright is not installed") from error
        self._playwright = sync_playwright().start()
        self._browser = self._playwright.chromium.launch(headless=headless)
        self._page = self._browser.new_page()
        self._page.set_default_timeout(timeout_ms)

    @property
    def current(self):
        return self._page

    def open(self, url: str) -> BrowserPage:
        self._page.goto(url, wait_until="domcontentloaded")
        return self._page_data()

    def back(self) -> BrowserPage:
        self._page.go_back(wait_until="domcontentloaded")
        return self._page_data()

    def forward(self) -> BrowserPage:
        self._page.go_forward(wait_until="domcontentloaded")
        return self._page_data()

    def click(self, identifier: str) -> BrowserPage:
        self._page.locator(identifier).click()
        return self._page_data()

    def enter_text(self, identifier: str, text: str) -> BrowserPage:
        self._page.locator(identifier).fill(text)
        return self._page_data()

    def close(self) -> None:
        self._browser.close()
        self._playwright.stop()

    def _page_data(self) -> BrowserPage:
        elements = tuple(
            BrowserElement(f"{tag}:{index}", tag, locator.inner_text()[:200])
            for tag in ("button", "input")
            for index, locator in enumerate(self._page.locator(tag).all()[:100])
        )
        return BrowserPage(
            url=self._page.url,
            title=self._page.title(),
            visible_text=self._page.locator("body").inner_text(),
            links=tuple(self._page.locator("a").all_inner_texts()[:100]),
            elements=elements,
        )
