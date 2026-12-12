"""Ashby public job board API: https://api.ashbyhq.com/posting-api/job-board/{name}"""

from __future__ import annotations

from datetime import datetime

import httpx

from scout.models import Job

URL = "https://api.ashbyhq.com/posting-api/job-board/{token}?includeCompensation=false"


def parse(data: dict, company: str) -> list[Job]:
    jobs = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        loc = j.get("location") or ""
        published = j.get("publishedAt")
        jobs.append(
            Job(
                source="ashby",
                company=company,
                title=(j.get("title") or "").strip(),
                location=loc,
                remote=bool(j.get("isRemote")) or "remote" in loc.lower(),
                url=j.get("jobUrl", ""),
                posted_at=(
                    datetime.fromisoformat(published.replace("Z", "+00:00")) if published else None
                ),
                description=j.get("descriptionPlain") or "",
            )
        )
    return jobs


def fetch(c: httpx.Client, token: str, company: str) -> list[Job]:
    r = c.get(URL.format(token=token))
    r.raise_for_status()
    return parse(r.json(), company)
