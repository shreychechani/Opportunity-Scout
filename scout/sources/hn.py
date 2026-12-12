"""Hacker News "Ask HN: Who is hiring?" via the public Algolia API.

Each top-level comment is one company. By convention the first line looks like
"Company | Role | Location | REMOTE | ...", which is parsed best-effort.
"""

from __future__ import annotations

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


def parse_thread(item: dict) -> list[Job]:
    jobs = []
    for child in item.get("children", []):
        text = html_to_text(child.get("text") or "")
        if not text:
            continue
        first = text.splitlines()[0]
        parts = [p.strip() for p in first.split("|")]
        if len(parts) < 2:
            continue
        company, title = parts[0], parts[1]
        location = next((p for p in parts[2:] if p and not p.lower().startswith("http")), "")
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
