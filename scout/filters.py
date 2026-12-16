"""Hard filters: cheap rules that run before any model call. Each returns a reason or None."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

from scout.config import Filters
from scout.models import Job


def _has(text: str, words: list[str]) -> str | None:
    low = text.lower()
    for w in words:
        if re.search(rf"(?<![a-z]){re.escape(w.lower())}(?![a-z])", low):
            return w
    return None


def too_old(job: Job, f: Filters, now: datetime | None = None) -> str | None:
    if job.posted_at is None:
        return None  # unknown age: let it through, the scorer still sees it
    now = now or datetime.now(UTC)
    posted = job.posted_at if job.posted_at.tzinfo else job.posted_at.replace(tzinfo=UTC)
    if now - posted > timedelta(days=f.max_age_days):
        return f"older than {f.max_age_days} days"
    return None


def wrong_level(job: Job, f: Filters) -> str | None:
    hit = _has(job.title, f.exclude_keywords)
    return f"title has '{hit}'" if hit else None


def off_topic(job: Job, f: Filters) -> str | None:
    if not f.include_keywords:
        return None
    if _has(job.title, f.include_keywords) or _has(job.description[:1500], f.include_keywords):
        return None
    return "no target keyword"


def wrong_place(job: Job, f: Filters) -> str | None:
    if not f.require_location_match or not f.locations_allow:
        return None
    if _has(job.location, f.locations_allow):
        return None
    if not job.location:
        return None  # many HN posts omit it (or say only "remote"); the scorer decides
    # The remote flag alone is not enough: boards mark "remote within Poland" or "remote, US
    # only" as remote too, with the country in the location. A named place must be allowed.
    return f"location '{job.location}'"


RULES = (too_old, wrong_level, off_topic, wrong_place)


def apply(jobs: list[Job], f: Filters) -> tuple[list[Job], dict[str, str]]:
    """Return (kept jobs, {fingerprint: reason dropped})."""
    kept, dropped = [], {}
    for job in jobs:
        reason = next((r for rule in RULES if (r := rule(job, f))), None)
        if reason:
            dropped[job.fingerprint] = reason
        else:
            kept.append(job)
    return kept, dropped
