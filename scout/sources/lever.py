"""Lever public postings API: https://api.lever.co/v0/postings/{site}?mode=json"""

from __future__ import annotations

from datetime import UTC, datetime

import httpx

from scout.models import Job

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
                description=j.get("descriptionPlain") or "",
            )
        )
    return jobs


def fetch(c: httpx.Client, token: str, company: str) -> list[Job]:
    r = c.get(URL.format(token=token))
    r.raise_for_status()
    return parse(r.json(), company)
