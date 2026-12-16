"""Hacker News "Ask HN: Who is hiring?" via the public Algolia API.

Each top-level comment is one company. By convention the first line looks like
"Company | Role | Location | REMOTE | ...", which is parsed best-effort.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

import httpx

from scout.models import Job
from scout.sources.util import html_to_text

SEARCH = (
    "https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring"
    "&query=who%20is%20hiring&hitsPerPage=5"
)
ITEM = "https://hn.algolia.com/api/v1/items/{id}"


def latest_thread_id(search: dict) -> int | None:
    for hit in search.get("hits", []):
        if "who is hiring" in (hit.get("title") or "").lower():
            return int(hit["objectID"])
    return None


# People looking for work sometimes post in the hiring thread, in the "Who wants to be hired?"
# template. They are not openings.
CANDIDATE_POST = re.compile(r"^\s*seeking work\b|^\s*location:.*willing to relocate", re.I | re.S)
# Fields that describe the contract or pay, never the place.
JOB_TYPE = re.compile(
    r"^(full[- ]?time|part[- ]?time|contract(or)?|freelance|internships?|permanent|"
    r"equity|salary.*|visa.*|[$€£₹].*|[\d.,]+\s*k\b.*)$",
    re.I,
)
ROLE_WORDS = re.compile(
    r"engineer|developer|scientist|designer|intern|new grads?|researcher|manager|founding|"
    r"devops|\bsre\b|\bml\b|\bai\b",
    re.I,
)
PLACE_WORDS = re.compile(r"remote|on-?site|hybrid|anywhere|worldwide", re.I)


def split_first_line(first: str) -> tuple[str, str, str] | None:
    """(company, title, location) from "Company | Role | Location | ...", best effort.

    Posters don't all follow the order: some write "Company | Location | Role", and many put
    "Full-time" or the salary where the location would be.
    """
    parts = [p.strip() for p in first.split("|")]
    if len(parts) < 2:
        return None
    company = parts[0]
    fields = [p for p in parts[1:] if p and not p.lower().startswith("http")]
    if not fields:
        return None
    title = fields[0]
    if PLACE_WORDS.search(title) and not ROLE_WORDS.search(title):
        title = next((f for f in fields[1:] if ROLE_WORDS.search(f)), title)
    location = next((f for f in fields if f != title and not JOB_TYPE.match(f)), "")
    return company, title, location


def parse_thread(item: dict) -> list[Job]:
    jobs = []
    for child in item.get("children", []):
        text = html_to_text(child.get("text") or "")
        if not text or CANDIDATE_POST.search(text[:400]):
            continue
        first = text.splitlines()[0]
        split = split_first_line(first)
        if split is None:
            continue
        company, title, location = split
        created = child.get("created_at_i")
        jobs.append(
            Job(
                source="hn",
                company=company[:80],
                title=title[:120],
                location=location[:80],
                remote="remote" in first.lower(),
                url=f"https://news.ycombinator.com/item?id={child.get('id')}",
                posted_at=datetime.fromtimestamp(created, tz=UTC) if created else None,
                description=text[:4000],
            )
        )
    return jobs


def fetch(c: httpx.Client) -> list[Job]:
    s = c.get(SEARCH)
    s.raise_for_status()
    tid = latest_thread_id(s.json())
    if tid is None:
        return []
    r = c.get(ITEM.format(id=tid))
    r.raise_for_status()
    return parse_thread(r.json())
