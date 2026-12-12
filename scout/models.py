"""Typed records that move through the pipeline.

Everything a model returns is parsed into one of these classes, so bad output fails loudly
at the boundary instead of leaking into the database.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


def fingerprint(company: str, title: str, location: str) -> str:
    """Stable id for a role, so the same job from two sources is stored once."""
    norm = "|".join(re.sub(r"\s+", " ", s.strip().lower()) for s in (company, title, location))
    return hashlib.sha1(norm.encode()).hexdigest()[:16]


class Job(BaseModel):
    source: str  # greenhouse | lever | ashby | hn | manual
    company: str
    title: str
    location: str = ""
    remote: bool = False
    url: str = ""
    posted_at: datetime | None = None
    description: str = ""

    @property
    def fingerprint(self) -> str:
        return fingerprint(self.company, self.title, self.location)


class Evidence(BaseModel):
    id: str
    title: str
    proof: str = ""  # one line a stranger can check, ideally with a number
    link: str = ""
    skills: list[str] = Field(default_factory=list)


class Targets(BaseModel):
    roles: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    start: str = ""


class Profile(BaseModel):
    name: str
    headline: str = ""
    targets: Targets = Field(default_factory=Targets)
    links: dict[str, str] = Field(default_factory=dict)
    skills: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)

    def evidence_ids(self) -> set[str]:
        return {e.id for e in self.evidence}

    def evidence_by_id(self, eid: str) -> Evidence | None:
        return next((e for e in self.evidence if e.id == eid), None)


class Score(BaseModel):
    fit: int = Field(ge=0, le=100)
    why_fit: str
    missing: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    level_ok: bool = True

    @field_validator("fit", mode="before")
    @classmethod
    def clamp(cls, v: object) -> int:
        try:
            return max(0, min(100, int(v)))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            # ValueError becomes a normal ValidationError, so the caller can retry
            raise ValueError(f"fit must be a number, got {v!r}") from None


class Contact(BaseModel):
    name: str = ""
    role: str = ""
    channel: Literal["linkedin", "x", "email", "form", "other"] = "form"
    url: str = ""
    confidence: Literal["low", "medium", "high"] = "low"
    source_url: str = ""  # where this contact was found; required for anything but "form"


class Draft(BaseModel):
    message: str
    cited_evidence_ids: list[str] = Field(default_factory=list)
    company_fact: str = ""  # the specific thing about the company the hook refers to
    style: str = ""  # which ask Scout assigned (steps.STYLES); set by code, never by the model


class CriticResult(BaseModel):
    passed: bool
    problems: list[str] = Field(default_factory=list)


EventType = Literal[
    "shown",
    "relevant",
    "skipped",
    "sent",
    "followup_due",
    "followed_up",
    "replied",
    "interview",
    "rejected",
    "ghosted",
]
