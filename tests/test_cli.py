"""CLI behaviour that touches the real database. No network: collection is faked."""

import sqlite3
from datetime import UTC, datetime

import pytest
from typer.testing import CliRunner

from scout import cli, pipeline
from scout.models import Job

CONFIG = """timezone: Asia/Kolkata
filters:
  include_keywords: [ai, llm, python]
  exclude_keywords: [senior]
  locations_allow: [india, remote]
"""
PROFILE = """name: Test Student
skills: [Python, LLMs]
evidence:
  - {id: ev1, title: RAG cost work, proof: "Benchmarked 25 production traces"}
"""


def job(company: str) -> Job:
    return Job(
        source="ashby",
        company=company,
        title="AI Engineer",
        location="Remote",
        remote=True,
        url=f"https://jobs.example.com/{company}",
        posted_at=datetime.now(UTC),
        description="Python LLM agents",
    )


@pytest.fixture
def home(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    (data / "config.yaml").write_text(CONFIG)
    (data / "profile.yaml").write_text(PROFILE)
    (data / "watchlist.csv").write_text("company,ats,token,notes\n")
    monkeypatch.setenv("SCOUT_HOME", str(tmp_path))
    jobs = [job("Acme"), job("Beta")]
    monkeypatch.setattr(pipeline, "collect_live", lambda cfg, include_hn=True: lambda: (jobs, []))
    return data / "scout.db"


def counts(db) -> dict[str, int]:
    if not db.exists():
        return {}
    con = sqlite3.connect(db)
    return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("jobs", "picks")}


def test_dry_run_never_writes_to_the_real_database(home):
    # Fake scores and picks in the real db would start real 30-day company cooldowns.
    r = CliRunner().invoke(cli.app, ["run", "--dry-run", "--no-hn"])
    assert r.exit_code == 0, r.output
    assert "nothing is saved" in r.output and "picks 2" in r.output
    assert counts(home).get("picks", 0) == 0 and counts(home).get("jobs", 0) == 0


def test_collect_still_saves_to_the_real_database(home):
    r = CliRunner().invoke(cli.app, ["collect"])
    assert r.exit_code == 0, r.output
    assert counts(home)["jobs"] == 2
