"""The one web-fetch tool the contact-finder agent may use: public pages, text only.

Refuses non-http(s) URLs, LinkedIn (its terms forbid scraping, and redirects are checked too)
and private, loopback or link-local addresses, so a URL planted in a job post can't make the
agent probe your network or a cloud runner's metadata service.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import httpx

from scout.sources import USER_AGENT, html_to_text

# Sites whose terms forbid automated access. Public to a person is not allowed for a bot.
BLOCKED_HOSTS = ("linkedin.com", "lnkd.in", "ycombinator.com")


def _host_ok(url: str) -> str | None:
    """Return a reason the URL is refused, or None if it is fine."""
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return "Only public http(s) URLs are allowed."
    host = p.hostname.lower()
    if any(host == b or host.endswith("." + b) for b in BLOCKED_HOSTS):
        return (
            "LinkedIn and YC pages are not fetched (their terms forbid automated access). "
            "Use the posting or the company's own website instead."
        )
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError):
        return "That host does not resolve."
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return "Private or local addresses are not allowed."
    return None


def fetch_page(url: str, max_chars: int = 6000) -> str:
    reason = _host_ok(url)
    if reason:
        return reason
    try:
        r = httpx.get(url, timeout=15, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
    except Exception as e:  # any network or URL error is a tool result, never a crash
        return f"Fetch failed: {type(e).__name__}"
    final = str(r.url)
    if final != url and (reason := _host_ok(final)):
        return f"Redirected to a refused address. {reason}"
    return html_to_text(r.text)[:max_chars]
