"""Lever public postings API: https://api.lever.co/v0/postings/{site}?mode=json"""

from __future__ import annotations

from datetime import UTC, datetime

import httpx

from scout.models import Job
from scout.sources.util import html_to_text

URL = "https://api.lever.co/v0/postings/{token}?mode=json"


def parse(data: list, company: str) -> list[Job]:
    jobs = []
    for j in data:
        cats = j.get("categories") or {}
        loc = cats.get("location") or ", ".join(cats.get("allLocations") or [])
        workplace = (j.get("workplaceType") or "").lower()
        created = j.get("createdAt")
        jobs.append(
            Job(
                source="lever",
                company=company,
                title=(j.get("text") or "").strip(),
                location=loc or "",
                remote=workplace == "remote" or "remote" in (loc or "").lower(),
                url=j.get("hostedUrl", ""),
                posted_at=datetime.fromtimestamp(created / 1000, tz=UTC) if created else None,
                description=_full_text(j),
            )
        )
    return jobs


def _full_text(j: dict) -> str:
    """Lever splits a posting: intro in `descriptionPlain`, then Requirements/Responsibilities
    as `lists` (a heading + HTML bullets), then `additionalPlain`. The lists are often most of
    the posting and what the scorer needs, so join all three. Some postings leave the plain
    fields empty and put everything in HTML `description`; convert that instead."""
    parts = [j.get("descriptionPlain") or html_to_text(j.get("description") or "")]
    for section in j.get("lists") or []:
        parts.append(f"{section.get('text') or ''}\n{html_to_text(section.get('content') or '')}")
    parts.append(j.get("additionalPlain") or "")
    return "\n\n".join(p.strip() for p in parts if p.strip())


def fetch(c: httpx.Client, token: str, company: str) -> list[Job]:
    r = c.get(URL.format(token=token))
    r.raise_for_status()
    return parse(r.json(), company)
