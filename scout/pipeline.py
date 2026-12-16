"""The daily run, the follow-up pass, button handling and the weekly report.

`run()` takes its collaborators as arguments (store, llm, channel, collect function), so the
whole pipeline runs in tests with saved fixtures and a fake model.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

from scout import filters, steps
from scout.config import Config, load_watchlist, root
from scout.deliver import Card, render
from scout.llm import LLM, BudgetExceeded
from scout.models import Contact, Draft, Job, Profile, Score
from scout.store import Store, now

Collector = Callable[[], tuple[list[Job], list[str]]]


def collect_live(cfg: Config, include_hn: bool = True) -> Collector:
    """Real collector: watchlist boards + HN. Errors are recorded, not fatal."""

    def _collect() -> tuple[list[Job], list[str]]:
        from scout import sources

        jobs: list[Job] = []
        errors: list[str] = []
        with sources.client() as c:
            for row in load_watchlist(cfg):
                try:
                    jobs += sources.fetch_board(c, row["ats"], row["token"], row["company"])
                except Exception as e:  # one broken board must not stop the run
                    errors.append(f"{row['company']}: {type(e).__name__}: {e}"[:200])
            if include_hn:
                try:
                    jobs += sources.hn.fetch(c)
                except Exception as e:
                    errors.append(f"HN: {type(e).__name__}: {e}"[:200])
        return jobs, errors

    return _collect


def run(
    cfg: Config,
    profile: Profile,
    store: Store,
    llm: LLM,
    channel,
    collect: Collector,
    fetch_page=None,
    use_critic_model: bool = True,
    inbox_dir: Path | None = None,
) -> dict:
    started = now()
    jobs, errors = collect()
    new = [j for j in jobs if store.add_job(j)]
    pending = store.unscored_jobs(cfg.filters.max_age_days)
    manual = [j for j in pending if j.source == "manual"]  # you chose these: no filters
    candidates, dropped = filters.apply([j for j in pending if j.source != "manual"], cfg.filters)
    candidates = (manual + filters.scoring_order(candidates))[: cfg.max_scored_per_run]

    delivered = 0
    exported = 0
    try:
        for job in candidates:
            try:
                s, cost = steps.score(llm, cfg.llm.score_model, profile, job)
            except BudgetExceeded as e:
                errors.append(str(e))
                break  # stop scoring, but still pick from what is already scored
            except Exception as e:  # one bad answer must not stop the run
                errors.append(f"score {job.company}: {type(e).__name__}: {e}"[:200])
                continue
            store.save_score(job.fingerprint, s, cfg.llm.score_model, cost)

        # Pick from every recent scored-but-unpicked role, not just today's, so roles scored
        # in a run that hit its budget still get a chance tomorrow.
        recent = store.scored_unpicked(cfg.filters.max_age_days)
        if cfg.draft_in_claude_code:
            exported = export_scored(cfg, store, recent, inbox_dir)
            recent = []  # Claude Code picks and drafts from the file instead
        cooldown = store.companies_picked_since(cfg.company_cooldown_days)
        n = min(cfg.picks_per_day, cfg.max_picks_per_day)
        for rank, (job, s) in enumerate(steps.pick(recent, n, cfg.min_fit, cooldown), 1):
            pid = store.add_pick(job.fingerprint, rank)
            try:
                card = make_first_card(
                    cfg, profile, store, llm, pid, job, s, fetch_page, use_critic_model
                )
                channel.send(card, store)
            except BudgetExceeded as e:
                store.delete_pick(pid)  # not shown, so it must not count for the cooldown
                errors.append(str(e))
                break
            except Exception as e:
                store.delete_pick(pid)
                errors.append(f"card {job.company}: {type(e).__name__}: {e}"[:200])
                continue
            store.add_event(pid, "shown")
            delivered += 1
    finally:
        m = llm.meter
        summary = dict(
            started_at=started.isoformat(),
            jobs_seen=len(jobs),
            new_jobs=len(new),
            candidates=len(candidates),
            picks=delivered,
            tokens_in=m.tokens_in,
            tokens_out=m.tokens_out,
            cost_usd=round(m.cost_usd, 4),
            errors=json.dumps(errors),
        )
        store.log_run(**summary)
    summary["dropped"] = len(dropped)
    summary["exported"] = exported
    return summary


def export_scored(
    cfg: Config, store: Store, scored: list[tuple[Job, Score]], inbox_dir: Path | None = None
) -> int:
    """Write good-enough scored roles to data/inbox/<date>-scored.json for /scout-daily.

    Picks are not made here: Claude Code applies the company cooldown from data/tracker.csv,
    which is where Track A records what was drafted and sent.
    """
    fresh = [
        (j, s)
        for j, s in scored
        if s.fit >= cfg.min_fit and not store.get(f"scored-exported:{j.fingerprint}")
    ]
    fresh.sort(key=lambda js: -js[1].fit)
    out_dir = inbox_dir or root() / "data" / "inbox"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{now().date().isoformat()}-scored.json"
    # Append to today's file if the run happens twice, so the first run's roles aren't lost.
    rows = json.loads(out.read_text()) if out.exists() else []
    rows += [
        {"fingerprint": j.fingerprint, **j.model_dump(mode="json"), **s.model_dump()}
        for j, s in fresh
    ]
    rows.sort(key=lambda r: -r["fit"])
    out.write_text(json.dumps(rows, indent=1))
    for j, _ in fresh:
        store.set(f"scored-exported:{j.fingerprint}", now().date().isoformat())
    return len(fresh)


def make_first_card(
    cfg: Config,
    profile: Profile,
    store: Store,
    llm: LLM,
    pid: int,
    job: Job,
    s: Score,
    fetch_page=None,
    use_critic_model: bool = True,
    contact: Contact | None = None,
) -> Card:
    if contact is None:  # "Redo" passes the stored contact, so a good one is never replaced
        contact, _ = steps.find_contact(llm, cfg.llm.contact_model, job, fetch_page)
        store.save_contact(pid, contact)
    examples = store.example_messages()
    style = steps.next_style(store.style_counts())  # rotate asks so January's comparison is fair
    d, cost = steps.draft(llm, cfg.llm.draft_model, profile, job, s, contact, examples, style=style)
    verdict, ccost = steps.critique(llm, cfg.llm.critic_model, d, job, profile, use_critic_model)
    if not verdict.passed:  # one rewrite with the critic's notes
        d, cost2 = steps.draft(
            llm,
            cfg.llm.draft_model,
            profile,
            job,
            s,
            contact,
            examples,
            verdict.problems,
            style=style,
        )
        verdict, ccost2 = steps.critique(
            llm, cfg.llm.critic_model, d, job, profile, use_critic_model
        )
        cost, ccost = cost + cost2, ccost + ccost2
    store.save_draft(
        pid, "first", d, verdict.passed, verdict.problems, cfg.llm.draft_model, cost + ccost
    )
    who = contact.name or contact.role or "no named contact"
    contact_line = f"{who} via {contact.channel}: {contact.url} (confidence {contact.confidence})"
    text = render(
        pid,
        job.company,
        job.title,
        job.url,
        s.fit,
        s.why_fit,
        s.missing,
        contact_line,
        d.message,
        needs_edit=not verdict.passed,
    )
    return Card(pid, text)


def due_followups(cfg: Config, store: Store) -> list[int]:
    """Picks sent >= N days ago with no reply, rejection, follow-up or ghost mark yet."""
    due = []
    cutoff = now() - timedelta(days=cfg.followup_after_days)
    closing = {"replied", "interview", "rejected", "ghosted", "followup_due", "followed_up"}
    for pid in store.sent_pick_ids():
        evs = store.events(pid)
        sent_at = max(at for t, at in evs if t == "sent")
        if sent_at <= cutoff and not any(t in closing for t, _ in evs):
            due.append(pid)
    return due


def mark_ghosted(cfg: Config, store: Store) -> int:
    cutoff = now() - timedelta(days=cfg.ghost_after_days)
    n = 0
    for pid in store.sent_pick_ids():
        evs = store.events(pid)
        types = {t for t, _ in evs}
        sent_at = max(at for t, at in evs if t == "sent")
        if sent_at <= cutoff and not types & {"replied", "interview", "rejected", "ghosted"}:
            store.add_event(pid, "ghosted")
            n += 1
    return n


def run_followups(cfg: Config, profile: Profile, store: Store, llm: LLM, channel) -> int:
    if cfg.draft_in_claude_code:
        return 0  # /scout-followups drafts these in Claude Code
    count = 0
    for pid in due_followups(cfg, store):
        job = store.pick_job(pid)
        first = store.latest_draft(pid, "first")
        first_text = first["text"] if first else ""
        d, cost = steps.followup(llm, cfg.llm.critic_model, profile, job, first_text)
        problems = steps.rule_check(d, job, profile, max_words=steps.MAX_FOLLOWUP_WORDS)
        store.save_draft(pid, "followup", d, not problems, problems, cfg.llm.critic_model, cost)
        store.add_event(pid, "followup_due")
        text = (
            f"#{pid}  Follow up: {job.title} at {job.company}\nNo reply in "
            f"{cfg.followup_after_days} days. Suggested follow-up:\n\n{d.message}"
        )
        channel.send(Card(pid, text, kind="followup"), store)
        count += 1
    mark_ghosted(cfg, store)
    return count


def handle_action(
    cfg: Config,
    profile: Profile,
    store: Store,
    llm: LLM,
    channel,
    pid: int,
    action: str,
    payload: str | None,
) -> str | None:
    """One place for every button tap, CLI mark and bot command."""
    if action == "add":
        job = manual_job(payload or "")
        added = store.add_job(job)
        return "Added; it will be scored in the next run." if added else "Already seen."
    if action == "report":
        return weekly_report(store)
    if pid and not store.has_pick(pid):
        return f"There is no pick #{pid}."
    if action == "edit":
        return f"Reply to the card for #{pid} with your edited text and I'll save it."
    if action in ("edited", "edited_followup"):
        kind = "followup" if action == "edited_followup" else "first"
        prev = store.latest_draft(pid, kind)
        cited = json.loads(prev["cited"]) if prev else []
        store.save_draft(
            pid,
            kind,
            # keep the style, so your edit still counts for the style the pick was given
            Draft(
                message=payload or "",
                cited_evidence_ids=cited,
                style=(prev["style"] or "") if prev else "",
            ),
            True,
            [],
            "you",
            0.0,
            edited=True,
        )
        return f"Saved your edit for #{pid}. Tap Sent after you send it."
    if action == "regen":
        job = store.pick_job(pid)
        s = store.latest_score(store.pick_fp(pid))
        if s is None:
            return "No score stored for this pick."
        card = make_first_card(
            cfg, profile, store, llm, pid, job, s, contact=store.get_contact(pid)
        )
        channel.send(card, store)
        return None
    if action in ("relevant", "skipped"):
        store.rate_pick(pid, action)
    if action == "sent":
        store.rate_pick(pid, "relevant")
    if action in (
        "sent",
        "relevant",
        "skipped",
        "followed_up",
        "replied",
        "interview",
        "rejected",
        "ghosted",
    ):
        store.add_event(pid, action)
        if action in ("replied", "interview"):
            d = store.latest_draft(pid, "first")
            if d:
                store.promote_example(d["id"], action)
        return None
    return f"Unknown action '{action}'."


def manual_job(url_or_text: str) -> Job:
    """A job you found yourself (a LinkedIn or X post, a friend's message). No scraping."""
    url = url_or_text.split()[0] if url_or_text.startswith("http") else ""
    return Job(
        source="manual",
        company="(added by you)",
        title=url_or_text[:120],
        url=url,
        posted_at=now(),
        description=url_or_text,
    )


def weekly_report(store: Store, days: int = 7) -> str:
    since = (now() - timedelta(days=days)).isoformat()
    ev = Counter(r[0] for r in store.query("SELECT type FROM events WHERE at >= ?", [since]))
    all_ev = Counter(r[0] for r in store.query("SELECT type FROM events"))
    sent, replied = all_ev["sent"], all_ev["replied"] + all_ev["interview"]
    rate = f"{100 * replied / sent:.0f}%" if sent else "n/a"
    rel = ev["relevant"] + ev["sent"]
    precision = f"{100 * rel / (rel + ev['skipped']):.0f}%" if rel + ev["skipped"] else "n/a"
    cost = sum(
        r[0] or 0 for r in store.query("SELECT cost_usd FROM runs WHERE started_at >= ?", [since])
    )
    missing: Counter[str] = Counter()
    for r in store.query(
        "SELECT s.missing FROM scores s JOIN picks p ON p.job_fp = s.job_fp WHERE p.run_date >= ?",
        [since[:10]],
    ):
        missing.update(m.lower() for m in json.loads(r[0]))
    top = ", ".join(m for m, _ in missing.most_common(3)) or "none recorded"
    by_style = store.style_results()
    styles = (
        " | ".join(
            f"{st}: {sent} sent, {rep} replies ({100 * rep / sent:.0f}%)"
            if sent
            else f"{st}: 0 sent"
            for st, (sent, rep) in sorted(by_style.items())
        )
        or "no styled messages sent yet"
    )
    return (
        f"Last {days} days: {ev['shown']} picks shown, {ev['sent']} sent, "
        f"{ev['replied']} replies, {ev['interview']} interviews.\n"
        f"All-time reply rate: {rate} ({replied}/{sent}). Gate 1 is 15% over 30+ sent.\n"
        f"By ask style (all-time): {styles}.\n"
        f"Pick precision: {precision}. Model cost: ${cost:.2f}.\n"
        f"Most common gaps: {top}. Pick one and build a small project that shows it."
    )
