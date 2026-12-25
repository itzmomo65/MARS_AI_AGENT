"""Bounded, read-only web research tools for current information.

These tools deliberately use the standard library and return untrusted source
data.  They never execute page content, follow non-http URLs, or access local
network addresses.
"""

from __future__ import annotations

import html
import ipaddress
import re
import socket
from typing import Any
from urllib.parse import parse_qs, quote_plus, urlparse
from urllib.request import Request, urlopen

from mars.tools.base import Tool, ToolContext, ToolResult
from mars.tools.registry import ToolRegistry


_USER_AGENT = "MARS/1.0 (local research tool)"
_MAX_QUERY = 500
_MAX_BYTES = 512_000
_TIMEOUT = 12.0


def _public_http_url(value: str) -> str:
    if not isinstance(value, str) or len(value) > 2_000:
        raise ValueError("url must be a bounded string")
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("only public http(s) URLs are supported")
    host = parsed.hostname.casefold()
    if host in {"localhost", "localhost.localdomain"} or host.endswith(".local"):
        raise ValueError("local URLs are not allowed")
    try:
        addresses = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError as error:
        raise ValueError("host could not be resolved") from error
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError("private or local network URLs are not allowed")
    return value


def _read_bounded(response: Any) -> str:
    data = response.read(_MAX_BYTES + 1)
    if len(data) > _MAX_BYTES:
        raise ValueError("response exceeded the maximum size")
    charset = response.headers.get_content_charset() or "utf-8"
    return data.decode(charset, errors="replace")


def parse_results(body: str, limit: int = 5) -> list[dict[str, str]]:
    """Read DuckDuckGo's HTML results, unwrapping its redirect links."""
    def clean(value: str) -> str:
        return " ".join(html.unescape(re.sub(r"<[^>]+>", "", value)).split())

    results: list[dict[str, str]] = []
    links = list(re.finditer(r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>', body, re.I | re.S))
    for index, match in enumerate(links):
        url = html.unescape(match.group(1))
        parsed = urlparse(url)
        if (parsed.hostname or "").endswith("duckduckgo.com"):
            url = parse_qs(parsed.query).get("uddg", [""])[0]
        if not url.startswith("http"):
            continue  # Includes adverts, which have no uddg target.
        end = links[index + 1].start() if index + 1 < len(links) else len(body)
        snippet = re.search(r'class="result__snippet"[^>]*>(.*?)</(?:a|div|td)>', body[match.end():end], re.I | re.S)
        results.append({"title": clean(match.group(2))[:300], "url": url[:2_000], "snippet": clean(snippet.group(1))[:500] if snippet else ""})
        if len(results) >= limit:
            break
    return results


class WebSearchTool(Tool):
    name = "web_search"
    description = "Search the public web for current information and return bounded source titles, snippets, and URLs."
    input_schema = {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}
    output_schema = {"type": "object"}
    metadata = {"read_only": True, "untrusted_output": True, "max_results": 5}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        query = arguments["query"].strip()
        if not query or len(query) > _MAX_QUERY:
            raise ValueError("query must contain 1-500 characters")
        request = Request("https://html.duckduckgo.com/html/?q=" + quote_plus(query), headers={"User-Agent": _USER_AGENT})
        with urlopen(request, timeout=_TIMEOUT) as response:
            body = _read_bounded(response)
        results = parse_results(body)
        return ToolResult.success_result(self.name, {"query": query, "results": results}, {"untrusted": True, "source": "duckduckgo"})


class WebFetchTool(Tool):
    name = "web_fetch"
    description = "Fetch bounded text from one public HTTP or HTTPS source URL."
    input_schema = {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}
    output_schema = {"type": "object"}
    metadata = {"read_only": True, "untrusted_output": True, "max_bytes": _MAX_BYTES}

    def execute(self, arguments: dict[str, Any], context: ToolContext) -> ToolResult:
        url = _public_http_url(arguments["url"])
        request = Request(url, headers={"User-Agent": _USER_AGENT})
        with urlopen(request, timeout=_TIMEOUT) as response:
            body = _read_bounded(response)
        text = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>|<[^>]+>", " ", body, flags=re.I)
        text = " ".join(html.unescape(text).split())
        return ToolResult.success_result(self.name, {"url": url, "text": text[:_MAX_BYTES]}, {"untrusted": True})


def register_web_tools(registry: ToolRegistry) -> ToolRegistry:
    registry.register(WebSearchTool())
    registry.register(WebFetchTool())
    return registry

