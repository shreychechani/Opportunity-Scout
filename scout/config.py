"""Load config.yaml, the profile and the watchlist. All paths are relative to the project root."""

from __future__ import annotations

import csv
import os
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from scout.models import Profile


def root() -> Path:
    """Project root: $SCOUT_HOME if set, else the current directory."""
    return Path(os.environ.get("SCOUT_HOME", Path.cwd()))


class Filters(BaseModel):
    max_age_days: int = 7
    include_keywords: list[str] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    locations_allow: list[str] = Field(default_factory=list)
    require_location_match: bool = True


class LLMConfig(BaseModel):
    provider: str = "anthropic"  # anthropic | openai_compat | fake
    score_model: str = "claude-haiku-5-5"
    draft_model: str = "claude-sonnet-5-5"
    critic_model: str = "claude-haiku-5-5"
    contact_model: str = "claude-haiku-5-5"
    daily_budget_usd: float = 0.25
    openai_base_url: str = ""
    openai_model: str = ""
    openai_api_key_env: str = "OPENAI_API_KEY"  # variable holding the key, e.g. GROQ_API_KEY


class Paths(BaseModel):
    db: str = "data/scout.db"
    profile: str = "data/profile.yaml"
    watchlist: str = "data/watchlist.csv"


class Config(BaseModel):
    timezone: str = "Asia/Kolkata"
    picks_per_day: int = 3
    max_picks_per_day: int = 5
    min_fit: int = 60
    max_scored_per_run: int = 60
    company_cooldown_days: int = 30
    followup_after_days: int = 5
    ghost_after_days: int = 14
    # True on a free model (e.g. Groq): the run only collects, filters and scores, and writes
    # data/inbox/<date>-scored.json. /scout-daily in Claude Code then picks, finds contacts and
    # drafts, because cold messages are where a weaker model costs replies.
    draft_in_claude_code: bool = False
    filters: Filters = Field(default_factory=Filters)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    prices_per_million: dict[str, dict[str, float]] = Field(default_factory=dict)
    delivery: dict[str, str] = Field(default_factory=lambda: {"channel": "console"})
    paths: Paths = Field(default_factory=Paths)

    def path(self, name: str) -> Path:
        return root() / getattr(self.paths, name)


def load_config(path: Path | None = None) -> Config:
    path = path or root() / "data" / "config.yaml"
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Run `scout init` first.")
    return Config.model_validate(yaml.safe_load(path.read_text()) or {})


def load_profile(cfg: Config) -> Profile:
    p = cfg.path("profile")
    if not p.exists():
        raise FileNotFoundError(f"{p} not found. Copy data/profile.example.yaml and fill it in.")
    return Profile.model_validate(yaml.safe_load(p.read_text()))


def load_watchlist(cfg: Config) -> list[dict[str, str]]:
    """Rows of company,ats,token,notes. Lines starting with # are ignored."""
    p = cfg.path("watchlist")
    if not p.exists():
        return []
    lines = [ln for ln in p.read_text().splitlines() if ln.strip() and not ln.startswith("#")]
    rows = list(csv.DictReader(lines))
    return [r for r in rows if r.get("ats") and r.get("token")]
