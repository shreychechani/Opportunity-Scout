"""Greenhouse public job board API: https://boards-api.greenhouse.io/v1/boards/{token}/jobs"""

from __future__ import annotations

from datetime import datetime

import httpx

from scout.models import Job
from scout.sources.util import html_to_text

URL = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"


def parse(data: dict, company: str) -> list[Job]:
    jobs = []
    for j in data.get("jobs", []):
        loc = (j.get("location") or {}).get("name", "")
        posted = j.get("first_published") or j.get("updated_at")
        jobs.append(
            Job(
                source="greenhouse",
                company=j.get("company_name") or company,
                title=j.get("title", "").strip(),
                location=loc,
                remote="remote" in loc.lower(),
                url=j.get("absolute_url", ""),
                posted_at=datetime.fromisoformat(posted) if posted else None,
                description=html_to_text(j.get("content", "")),
            )
        )
    return jobs


def fetch(c: httpx.Client, token: str, company: str) -> list[Job]:
    r = c.get(URL.format(token=token))
    r.raise_for_status()
    return parse(r.json(), company)
