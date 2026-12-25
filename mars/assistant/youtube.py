"""Open YouTube in the default browser, going straight to a video when possible."""

import re
from urllib.parse import quote_plus
from urllib.request import Request, urlopen
import webbrowser

HOME = "https://www.youtube.com"


def _open(url: str) -> None:
    if not webbrowser.open_new_tab(url):
        raise RuntimeError("Windows could not open the browser")


def first_video(page: str) -> str | None:
    match = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', page)
    return match[1] if match else None


def _results_url(query: str) -> str:
    return f"{HOME}/results?search_query={quote_plus(query)}"


def open_home() -> str:
    _open(HOME)
    return "Opening YouTube."


def search(query: str) -> str:
    _open(_results_url(query))
    return f"Showing YouTube results for {query}."


def play(query: str) -> str:
    try:
        request = Request(_results_url(query), headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
        with urlopen(request, timeout=10) as response:
            video = first_video(response.read(3_000_000).decode("utf-8", errors="replace"))
    except OSError:
        video = None
    if video is None:
        return search(query)
    _open(f"{HOME}/watch?v={video}")
    return f"Playing the top YouTube result for {query}."
