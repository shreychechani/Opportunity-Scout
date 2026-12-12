"""Job sources. Each module has a pure `parse(...)`, tested on saved fixtures, and a thin
`fetch(...)`.

Only official public endpoints are used. Do not add scrapers for sites whose terms forbid it
(LinkedIn included): add the link by hand with `scout add <url>` instead.
"""

from __future__ import annotations

import re

import httpx

from scout.models import Job
from scout.sources import ashby, greenhouse, hn, lever
from scout.sources.util import html_to_text

USER_AGENT = "opportunity-scout/0.1 (personal job search; contact: see README)"

ADAPTERS = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby}


def client() -> httpx.Client:
    return httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT}, follow_redirects=True)


def fetch_board(c: httpx.Client, ats: str, token: str, company: str) -> list[Job]:
    mod = ADAPTERS.get(ats)
    if mod is None:
        raise ValueError(f"unknown ATS '{ats}' (expected one of {', '.join(ADAPTERS)})")
    return mod.fetch(c, token, company)


def detect_board(url: str) -> tuple[str, str] | None:
    """Turn a careers-page URL into (ats, token), e.g. jobs.lever.co/acme -> ('lever', 'acme')."""
    patterns = [
        (r"(?:job-)?boards(?:-api)?\.greenhouse\.io/(?:v1/boards/)?([\w-]+)", "greenhouse"),
        (r"jobs\.lever\.co/([\w.-]+)", "lever"),
        (r"api\.lever\.co/v0/postings/([\w.-]+)", "lever"),
        (r"jobs\.ashbyhq\.com/([\w.%-]+)", "ashby"),
        (r"api\.ashbyhq\.com/posting-api/job-board/([\w.%-]+)", "ashby"),
    ]
    for pat, ats in patterns:
        m = re.search(pat, url)
        if m:
            return ats, m.group(1)
    return None


__all__ = ["Job", "client", "html_to_text", "fetch_board", "detect_board", "hn"]
