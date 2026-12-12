"""Job sources. Each module has a pure `parse(...)`, tested on saved fixtures, and a thin
`fetch(...)`.

Only official public endpoints are used. Do not add scrapers for sites whose terms forbid it
(LinkedIn included): add the link by hand with `scout add <url>` instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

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


@dataclass
class BoardCheck:
    """What a board looks like right now, so a human can tell if it's the right company."""

    ats: str
    token: str
    name: str  # the board's own company name; only Greenhouse provides one
    count: int
    samples: list[str]  # up to 3 "Title [Location]": locations are what expose wrong boards
    problem: str  # "" when fine; otherwise a reason to refuse or warn


def summarize_board(ats: str, token: str, jobs: list[Job], name: str = "") -> BoardCheck:
    samples = [f"{j.title} [{j.location or 'no location'}]" for j in jobs[:3]]
    problem = "" if jobs else "no open jobs"
    return BoardCheck(ats, token, name, len(jobs), samples, problem)


def check_board(c: httpx.Client, ats: str, token: str) -> BoardCheck:
    """Fetch a board once and summarise it. Errors become plain-language `problem`s."""
    try:
        jobs = fetch_board(c, ats, token, token)
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        problem = "board not found (404)" if code == 404 else f"board returned HTTP {code}"
        return BoardCheck(ats, token, "", 0, [], problem)
    except (httpx.HTTPError, ValueError) as e:  # network trouble or a non-JSON reply
        return BoardCheck(ats, token, "", 0, [], f"could not reach board: {type(e).__name__}")
    name = greenhouse.fetch_name(c, token) if ats == "greenhouse" else ""
    return summarize_board(ats, token, jobs, name)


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


__all__ = [
    "Job",
    "BoardCheck",
    "client",
    "html_to_text",
    "fetch_board",
    "check_board",
    "summarize_board",
    "detect_board",
    "hn",
]
