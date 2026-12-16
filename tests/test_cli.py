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


def test_dry_run_in_scoring_only_mode_writes_no_inbox_file(home):
    # Fake scores in data/inbox/ would be read by /scout-daily as today's real scores.
    cfg = home.parent / "config.yaml"
    cfg.write_text(CONFIG + "draft_in_claude_code: true\n")
    r = CliRunner().invoke(cli.app, ["run", "--dry-run", "--no-hn"])
    assert r.exit_code == 0, r.output
    assert "scored roles written" in r.output
    assert not (home.parent / "inbox").exists()


def test_collect_still_saves_to_the_real_database(home):
    r = CliRunner().invoke(cli.app, ["collect"])
    assert r.exit_code == 0, r.output
    assert counts(home)["jobs"] == 2


def test_eval_live_loads_keys_and_checks_prices(home, monkeypatch):
    # Bug found on the first Groq run: `scout eval --live` never called load_env(), so the
    # API key was never set and the provider answered 401 Invalid API Key.
    import scout.evals

    called = []
    monkeypatch.setattr(cli, "load_env", lambda: called.append("env"))
    monkeypatch.setattr(cli, "check_prices", lambda cfg: called.append("prices"))
    monkeypatch.setattr(scout.evals, "main", lambda live: 0)
    r = CliRunner().invoke(cli.app, ["eval", "--live"])
    assert r.exit_code == 0, r.output
    assert called == ["env", "prices"]


def test_eval_offline_needs_no_keys(home, monkeypatch):
    import scout.evals

    called = []
    monkeypatch.setattr(cli, "load_env", lambda: called.append("env"))
    monkeypatch.setattr(scout.evals, "main", lambda live: 0)
    assert CliRunner().invoke(cli.app, ["eval"]).exit_code == 0
    assert called == []


def test_load_env_skips_blank_placeholders(tmp_path, monkeypatch):
    # A template line `KEY=` left above the real `KEY=value` used to win, leaving the key blank.
    f = tmp_path / "keys"
    f.write_text("SCOUT_T_KEY=\nSCOUT_T_KEY=real-value\n")
    monkeypatch.delenv("SCOUT_T_KEY", raising=False)
    cli.load_env(f)
    import os

    assert os.environ["SCOUT_T_KEY"] == "real-value"


def test_load_env_accepts_export_prefix_and_single_quotes(tmp_path, monkeypatch):
    # Both are common in shell-style env files; misreading them sends a broken key (401).
    f = tmp_path / "keys"
    f.write_text("export SCOUT_T_A=one\nSCOUT_T_B='two'\nSCOUT_T_C = \"three\"  \n")
    for k in ("SCOUT_T_A", "SCOUT_T_B", "SCOUT_T_C"):
        monkeypatch.delenv(k, raising=False)
    cli.load_env(f)
    import os

    assert [os.environ[k] for k in ("SCOUT_T_A", "SCOUT_T_B", "SCOUT_T_C")] == [
        "one",
        "two",
        "three",
    ]
