from datetime import UTC, datetime, timedelta

from scout import pipeline
from scout.llm import FakeLLM
from scout.models import Job
from scout.store import Store


class Capture:
    def __init__(self):
        self.cards = []

    def send(self, card, store=None):
        self.cards.append(card)

    def process_updates(self, store, on_action, timeout=0):
        return 0


def fresh(company, title, desc="Python LLM RAG agent work"):
    return Job(
        source="greenhouse",
        company=company,
        title=title,
        location="Remote",
        remote=True,
        url=f"https://example.com/{company}",
        posted_at=datetime.now(UTC),
        description=desc,
    )


def test_end_to_end_with_fake_model(cfg, profile):
    store, llm, ch = Store(":memory:"), FakeLLM(), Capture()
    jobs = [
        fresh("A", "AI Engineer Intern"),
        fresh("B", "ML Engineer"),
        fresh("C", "Senior AI Engineer"),
        fresh("A", "AI Engineer II"),
    ]
    summary = pipeline.run(cfg, profile, store, llm, ch, lambda: (jobs, []), use_critic_model=False)
    assert summary["new_jobs"] == 4
    assert summary["candidates"] == 3  # the senior role is filtered out
    assert summary["picks"] == 2  # one per company: A and B
    assert len(ch.cards) == 2 and "Draft:" in ch.cards[0].text
    assert store.latest_draft(ch.cards[0].pick_id) is not None

    again = pipeline.run(cfg, profile, store, llm, ch, lambda: (jobs, []), use_critic_model=False)
    assert again["new_jobs"] == 0  # duplicates are not re-scored


def test_events_followups_and_report(cfg, profile):
    store, llm, ch = Store(":memory:"), FakeLLM(), Capture()
    pipeline.run(
        cfg,
        profile,
        store,
        llm,
        ch,
        lambda: ([fresh("A", "AI Engineer")], []),
        use_critic_model=False,
    )
    pid = ch.cards[0].pick_id
    act = lambda a, p=None: pipeline.handle_action(cfg, profile, store, llm, ch, pid, a, p)  # noqa: E731

    store.add_event(pid, "sent", at=datetime.now(UTC) - timedelta(days=6))
    assert pipeline.due_followups(cfg, store) == [pid]
    assert pipeline.run_followups(cfg, profile, store, llm, ch) == 1
    assert pipeline.due_followups(cfg, store) == []  # not nagged twice

    act("replied")
    report = pipeline.weekly_report(store)
    assert "reply rate: 100% (1/1)" in report
    assert store.example_messages()  # replied draft became an example


def test_edit_and_manual_add(cfg, profile):
    store, llm, ch = Store(":memory:"), FakeLLM(), Capture()
    pipeline.run(
        cfg,
        profile,
        store,
        llm,
        ch,
        lambda: ([fresh("A", "AI Engineer")], []),
        use_critic_model=False,
    )
    pid = ch.cards[0].pick_id
    msg = pipeline.handle_action(cfg, profile, store, llm, ch, pid, "edited", "My own words")
    assert "Saved" in msg and store.latest_draft(pid)["text"] == "My own words"
    out = pipeline.handle_action(
        cfg,
        profile,
        store,
        llm,
        ch,
        0,
        "add",
        "https://x.com/founder/status/1 hiring AI interns: Python, LLM agents",
    )
    assert out.startswith("Added")
    pipeline.run(cfg, profile, store, llm, ch, lambda: ([], []), use_critic_model=False)
    assert "(added by you)" in ch.cards[-1].text  # manual roles skip the filters


def test_styles_alternate_are_stored_and_reported(cfg, profile):
    store, llm, ch = Store(":memory:"), FakeLLM(), Capture()
    jobs = [fresh("A", "AI Engineer"), fresh("B", "ML Engineer")]
    pipeline.run(cfg, profile, store, llm, ch, lambda: (jobs, []), use_critic_model=False)
    styles = [store.latest_draft(c.pick_id)["style"] for c in ch.cards]
    assert sorted(styles) == ["demo-ask", "question-ask"]

    first = ch.cards[0].pick_id
    act = lambda a, p=None: pipeline.handle_action(cfg, profile, store, llm, ch, first, a, p)  # noqa: E731
    act("edited", "Hi, my own edit.")  # your edit stays in the same style bucket
    assert store.latest_draft(first)["style"] == styles[0]

    for c in ch.cards:
        store.add_event(c.pick_id, "sent")
    act("replied")
    report = pipeline.weekly_report(store)
    assert f"{styles[0]}: 1 sent, 1 replies (100%)" in report
    assert f"{styles[1]}: 1 sent, 0 replies (0%)" in report


def test_old_database_without_style_column_still_opens(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE drafts (id INTEGER PRIMARY KEY, pick_id INTEGER, kind TEXT, text TEXT,"
        " cited TEXT, company_fact TEXT, critic_passed INTEGER, critic_notes TEXT, model TEXT,"
        " cost_usd REAL, edited INTEGER DEFAULT 0, created_at TEXT)"
    )
    old.commit()
    old.close()
    store = Store(path)
    cols = [r[1] for r in store.db.execute("PRAGMA table_info(drafts)")]
    assert "style" in cols


def test_scoring_only_hands_scored_roles_to_claude_code(cfg, profile, tmp_path, monkeypatch):
    """Track B on a free model scores; drafting is left to /scout-daily in Claude Code."""
    import json

    monkeypatch.setenv("SCOUT_HOME", str(tmp_path))
    cfg.draft_in_claude_code = True
    store, llm, ch = Store(":memory:"), FakeLLM(), Capture()
    jobs = [fresh("A", "AI Engineer Intern"), fresh("B", "ML Engineer")]

    summary = pipeline.run(cfg, profile, store, llm, ch, lambda: (jobs, []), use_critic_model=False)

    assert summary["candidates"] == 2  # both were scored by the model
    assert summary["picks"] == 0 and ch.cards == []  # no picks, contacts or drafts here
    out = tmp_path / "data" / "inbox" / f"{summary['started_at'][:10]}-scored.json"
    rows = json.loads(out.read_text())
    assert {r["company"] for r in rows} == {"A", "B"}
    assert all(r["fit"] >= cfg.min_fit for r in rows)
    assert rows == sorted(rows, key=lambda r: -r["fit"])  # best first
    assert {"fingerprint", "url", "why_fit", "missing"} <= rows[0].keys()

    # The same roles are not handed over a second time.
    again = pipeline.run(cfg, profile, store, llm, ch, lambda: (jobs, []), use_critic_model=False)
    assert again["exported"] == 0
    # Follow-ups are drafted by /scout-followups in this mode, not by the free model.
    assert pipeline.run_followups(cfg, profile, store, llm, ch) == 0
