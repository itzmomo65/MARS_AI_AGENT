"""Turn a spoken website name into an address."""

import re
from urllib.parse import quote_plus

SITES = {
    "google": "google.com", "gmail": "mail.google.com", "google maps": "maps.google.com", "maps": "maps.google.com",
    "google drive": "drive.google.com", "instagram": "instagram.com", "facebook": "facebook.com",
    "github": "github.com", "amazon": "amazon.in", "flipkart": "flipkart.com", "wikipedia": "wikipedia.org",
    "chatgpt": "chatgpt.com", "claude": "claude.ai", "netflix": "netflix.com", "twitter": "x.com",
    "linkedin": "linkedin.com", "reddit": "reddit.com", "whatsapp web": "web.whatsapp.com",
}
DOMAIN = re.compile(r"(?:[a-z0-9-]+\.)+(?:com|in|org|net|io|ai|co|edu|gov|dev|app|tv|me|info)(?:/[\w./-]*)?")


def address(name: str, asked_for_site: bool) -> str | None:
    """Return a URL, or None when this does not look like a website."""
    name = re.sub(r" ?\bdot\b ?", ".", name.strip())
    name = re.sub(r"^(?:https?://)?(?:www\.)?", "", name)
    if name in SITES:
        return f"https://{SITES[name]}"
    if DOMAIN.fullmatch(name):
        return f"https://{name}"
    return f"https://www.google.com/search?q={quote_plus(name)}" if asked_for_site else None
