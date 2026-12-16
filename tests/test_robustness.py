"""Regression tests for failure paths found in code review."""

import json
from datetime import UTC, datetime, timedelta

import pytest
import typer

from scout import pipeline, steps, web
from scout.cli import check_prices
from scout.config import Config
from scout.deliver import Telegram
from scout.llm import BudgetExceeded, FakeLLM, _fake_draft
from scout.models import Contact, Job
from scout.store import Store


class Capture:
    def __init__(self):
        self.cards = []

    def send(self, card, store=None):
        self.cards.append(card)

    def process_updates(self, store, on_action, timeout=0):
        return 0


def fresh(company, title="AI Engineer"):
    return Job(
        source="greenhouse",
        company=company,
        title=title,
        location="Remote",
        remote=True,
        url=f"https://example.com/{company}",
        posted_at=datetime.now(UTC),
        description="Python LLM RAG agent work",
    )


def test_bad_draft_for_one_pick_does_not_stop_the_run(cfg, profile):
    def draft(prompt):
        if "Company: A" in prompt:
            return {"message": 1}  # invalid twice -> ValueError
        return _fake_draft(prompt)

    store, ch = Store(":memory:"), Capture()
    llm = FakeLLM(responders={"draft": draft})
    s = pipeline.run(
        cfg, profile, store, llm, ch, lambda: ([fresh("A"), fresh("B")], []), use_critic_model=False
    )
    assert s["picks"] == 1 and "card A" in s["errors"]
    assert "a" not in store.companies_picked_since(30)  # failed pick doesn't block A for 30 days
    assert len(store.query("SELECT * FROM runs")) == 1  # the run is still logged


def test_roles_scored_before_budget_runs_out_are_picked_later(cfg, profile):
    cfg.picks_per_day = 1
    calls = {"n": 0}

    def score(prompt):
        calls["n"] += 1
        if calls["n"] > 2:
            raise BudgetExceeded("cap")
        return {
            "fit": 90 - calls["n"],
            "why_fit": "x",
            "missing": [],
            "evidence_ids": ["ev1"],
            "level_ok": True,
        }

    store, ch = Store(":memory:"), Capture()
    llm = FakeLLM(responders={"score": score})
    jobs = [fresh("A"), fresh("B"), fresh("C")]
    first = pipeline.run(cfg, profile, store, llm, ch, lambda: (jobs, []), use_critic_model=False)
    assert first["picks"] == 1 and "cap" in first["errors"]
    second = pipeline.run(cfg, profile, store, llm, ch, lambda: ([], []), use_critic_model=False)
    assert second["picks"] == 1  # the other role scored yesterday is not lost
    # Two different roles reach a card across the two runs (which two depends on scoring
    # order, newest first since 16 Dec; the point is that none scored is lost).
    assert len({c.text.split(" at ")[1].split()[0] for c in ch.cards}) == 2


def test_null_fit_is_retried_instead_of_crashing(profile):
    answers = iter(
        [
            {"fit": None, "why_fit": "x", "missing": [], "evidence_ids": [], "level_ok": True},
            {"fit": 70, "why_fit": "x", "missing": [], "evidence_ids": [], "level_ok": True},
        ]
    )
    s, _ = steps.score(
        FakeLLM(responders={"score": lambda p: next(answers)}), "m", profile, fresh("A")
    )
    assert s.fit == 70


class AgentLLM(FakeLLM):
    def __init__(self, final: dict, page: str):
        super().__init__()
        self.final, self.page = final, page

    def agent(self, *, model, system, prompt, tools, handlers, max_calls=5):
        out = handlers["fetch_page"]({"url": "https://acme.ai/team"})
        assert "<untrusted_web_page>" in out  # tool results are wrapped
        return json.dumps(self.final), 0.0


def test_contact_must_be_found_on_a_page_that_was_read():
    job = fresh("Acme")
    page = "Team: Jane Rao, CTO. jane@acme.ai"
    good = {
        "name": "Jane Rao",
        "role": "CTO",
        "channel": "email",
        "url": "mailto:jane@acme.ai",
        "confidence": "high",
        "source_url": "https://acme.ai/team",
    }
    c, _ = steps.find_contact(AgentLLM(good, page), "m", job, fetch_page=lambda u: page)
    assert c.url == "mailto:jane@acme.ai"

    guessed = {**good, "url": "mailto:jane.rao@acme.ai"}  # a pattern guess, not on the page
    c, _ = steps.find_contact(AgentLLM(guessed, page), "m", job, fetch_page=lambda u: page)
    assert c.channel == "form"

    unread = {**good, "source_url": "https://acme.ai/never-fetched"}
    c, _ = steps.find_contact(AgentLLM(unread, page), "m", job, fetch_page=lambda u: page)
    assert c.channel == "form"


def test_unknown_pick_ids_are_refused_and_never_break_followups(cfg, profile):
    store, ch = Store(":memory:"), Capture()
    msg = pipeline.handle_action(cfg, profile, store, FakeLLM(), ch, 99, "sent", None)
    assert "no pick #99" in msg
    store.add_event(99, "sent", at=datetime.now(UTC) - timedelta(days=9))  # stray old row
    assert pipeline.run_followups(cfg, profile, store, FakeLLM(), ch) == 0


def test_edit_button_and_followup_edits(cfg, profile):
    store, ch, llm = Store(":memory:"), Capture(), FakeLLM()
    pipeline.run(cfg, profile, store, llm, ch, lambda: ([fresh("A")], []), use_critic_model=False)
    pid = ch.cards[0].pick_id
    assert "Reply to the card" in pipeline.handle_action(
        cfg, profile, store, llm, ch, pid, "edit", None
    )
    pipeline.handle_action(cfg, profile, store, llm, ch, pid, "edited_followup", "Quick update")
    assert store.latest_draft(pid, "followup")["text"] == "Quick update"
    assert store.latest_draft(pid, "first")["text"] != "Quick update"


def test_redo_keeps_the_stored_contact(cfg, profile):
    store, ch, llm = Store(":memory:"), Capture(), FakeLLM()
    pipeline.run(cfg, profile, store, llm, ch, lambda: ([fresh("A")], []), use_critic_model=False)
    pid = ch.cards[0].pick_id
    store.save_contact(
        pid,
        Contact(
            name="Jane",
            channel="x",
            url="https://x.com/jane",
            confidence="high",
            source_url="https://acme.ai",
        ),
    )
    pipeline.handle_action(cfg, profile, store, llm, ch, pid, "regen", None)
    assert store.get_contact(pid).name == "Jane"


def test_unpriced_models_are_refused():
    cfg = Config()
    with pytest.raises(typer.BadParameter):
        check_prices(cfg)
    cfg.prices_per_million = {
        m: {"input": 1, "output": 1} for m in ("claude-haiku-5-5", "claude-sonnet-5-5")
    }
    check_prices(cfg)


def test_fetch_tool_refuses_unsafe_urls():
    assert "LinkedIn" in web.fetch_page("https://www.linkedin.com/in/someone")
    assert "LinkedIn" in web.fetch_page("https://lnkd.in/abc")
    # YC's terms of use forbid automated access to its site, so the YC directory is off too.
    yc = web.fetch_page("https://www.ycombinator.com/companies/example")
    assert "not fetched" in yc and "its YC page instead" not in yc
    assert "http(s)" in web.fetch_page("file:///etc/passwd")
    assert "Private" in web.fetch_page("http://127.0.0.1:8000/")
    assert "Private" in web.fetch_page("http://169.254.169.254/latest/meta-data/")


def test_one_bad_telegram_update_does_not_block_the_rest(cfg, profile):
    tg = Telegram(token="t", chat_id="42")
    updates = [
        {
            "update_id": 1,
            "callback_query": {"id": "a", "data": "sent:1", "message": {"chat": {"id": 42}}},
        },
        {
            "update_id": 2,
            "callback_query": {"id": "b", "data": "replied:2", "message": {"chat": {"id": 42}}},
        },
    ]
    said = []

    def fake_call(method, **payload):
        if method == "getUpdates":
            return updates
        if method == "answerCallbackQuery":
            raise RuntimeError("query is too old")  # late taps can't be answered
        said.append(payload.get("text"))
        return {"message_id": 1}

    tg._call = fake_call
    seen = []

    def on_action(pid, action, payload):
        seen.append((pid, action))
        if pid == 1:
            raise KeyError("boom")
        return None

    store = Store(":memory:")
    assert tg.process_updates(store, on_action) == 2
    assert seen == [(1, "sent"), (2, "replied")]
    assert store.get("tg_offset") == "3"
