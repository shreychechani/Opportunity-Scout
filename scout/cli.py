"""Command line: `scout --help` lists everything."""

from __future__ import annotations

import csv
import os
import shutil
import tempfile
import time
from pathlib import Path

import typer
import yaml

from scout import pipeline, web
from scout.config import Config, load_config, load_profile, load_watchlist, root
from scout.deliver import make_channel
from scout.llm import FakeLLM, Meter, make_llm
from scout.sources import BoardCheck, check_board, detect_board
from scout.sources import client as http_client
from scout.store import Store

app = typer.Typer(
    help="Opportunity Scout: finds roles, names a contact, drafts. You send.", no_args_is_help=True
)
watch = typer.Typer(help="Manage the company watchlist.")
app.add_typer(watch, name="watch")

EVENTS = [
    "sent",
    "relevant",
    "skipped",
    "followed_up",
    "replied",
    "interview",
    "rejected",
    "ghosted",
]


def load_env(path: Path | None = None) -> None:
    """Read KEY=VALUE lines from .env without overriding real environment variables."""
    env = path or root() / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                k = k.strip().removeprefix("export ").strip()  # shell-style `export KEY=...`
                v = v.strip().strip('"').strip("'")
                # Skip blank template lines (`KEY=`), so a filled-in line below them still wins.
                if v:
                    os.environ.setdefault(k, v)


def check_prices(cfg: Config) -> None:
    """Refuse to run a real model without a price: an unpriced model would make the spend
    cap silently useless."""
    if cfg.llm.provider == "openai_compat":
        models = {cfg.llm.openai_model}
    else:
        models = {
            cfg.llm.score_model,
            cfg.llm.draft_model,
            cfg.llm.critic_model,
            cfg.llm.contact_model,
        }
    missing = sorted(m for m in models if m not in cfg.prices_per_million)
    if missing:
        raise typer.BadParameter(
            f"No price for {', '.join(missing)} in data/config.yaml `prices_per_million`. "
            "Add one (use 0 for a free model) so the daily budget cap works."
        )


def context(dry_run: bool = False, need_channel: bool = True):
    load_env()
    cfg = load_config()
    if not dry_run and cfg.llm.provider != "fake":
        check_prices(cfg)
    meter = Meter(prices=cfg.prices_per_million, budget_usd=cfg.llm.daily_budget_usd)
    llm = (
        FakeLLM(meter)
        if dry_run
        else make_llm(
            cfg.llm.provider,
            meter,
            cfg.llm.openai_base_url,
            cfg.llm.openai_model,
            cfg.llm.openai_api_key_env,
        )
    )
    name = "console" if dry_run or not need_channel else cfg.delivery.get("channel", "console")
    return cfg, Store(cfg.path("db")), llm, make_channel(name)


@app.command()
def init() -> None:
    """Create data/config.yaml, profile.yaml, watchlist.csv and .env from the examples."""
    base = root()
    pairs = [
        ("data/config.example.yaml", "data/config.yaml"),
        ("data/profile.example.yaml", "data/profile.yaml"),
        ("data/watchlist.example.csv", "data/watchlist.csv"),
        (".env.example", ".env"),
    ]
    for src, dst in pairs:
        s, d = base / src, base / dst
        if d.exists():
            typer.echo(f"keep   {dst} (already exists)")
        elif s.exists():
            shutil.copy(s, d)
            typer.echo(f"create {dst}")
    typer.echo("Next: fill in data/profile.yaml and .env, then `scout watch add <careers-url>`.")


@app.command("profile-build")
def profile_build(
    resume: Path = typer.Option(None, help="Path to your resume PDF"),
    github: str = typer.Option("", help="Your GitHub username"),
) -> None:
    """Draft profile evidence from your resume and GitHub. Review the file afterwards."""
    from scout import profile_builder

    cfg, _, llm, _ = context(need_channel=False)
    profile = load_profile(cfg)
    new = profile_builder.build(
        profile, llm, cfg.llm.score_model, resume, github, os.environ.get("GITHUB_TOKEN", "")
    )
    out = cfg.path("profile")
    shutil.copy(out, out.with_suffix(".yaml.bak"))
    out.write_text(yaml.safe_dump(new.model_dump(), sort_keys=False, allow_unicode=True))
    typer.echo(
        f"Wrote {out} ({len(new.evidence)} evidence items). Backup: profile.yaml.bak. "
        "Now add a number to every `proof` line."
    )


def _status(chk: BoardCheck) -> str:
    """OK, WARN (real board, nobody hiring today: keep it) or FAIL (broken board: remove it)."""
    if not chk.problem:
        return "OK"
    return "WARN" if chk.problem == "no open jobs" else "FAIL"


def _print_check(company: str, chk: BoardCheck) -> None:
    status = _status(chk)
    named = f" | board name: {chk.name}" if chk.name else ""
    detail = chk.problem or f"{chk.count} open jobs"
    typer.echo(f"{status:<4} {company:<22} {chk.ats}/{chk.token:<18} {detail}{named}")
    for s in chk.samples:
        typer.echo(f"       - {s}")


@watch.command("add")
def watch_add(
    url: str,
    company: str = typer.Option("", help="Display name"),
    yes: bool = typer.Option(False, "--yes", help="Save without asking (still refuses bad boards)"),
    notes: str = typer.Option("", help='Tags or notes, e.g. "yc" or "funded-2026-12"'),
) -> None:
    """Add a company from its careers URL (Greenhouse, Lever or Ashby), after checking the board.

    The board is fetched once first, because a URL can point at a board that doesn't exist or
    at a different company with the same name (greenhouse 'nurix' is a US biotech).
    """
    cfg = load_config()
    found = detect_board(url)
    if not found:
        typer.echo("Not a Greenhouse, Lever or Ashby board. Add its roles by hand: scout add <url>")
        raise typer.Exit(1)
    ats, token = found
    path = cfg.path("watchlist")
    if not path.exists():
        path.write_text("company,ats,token,notes\n")
    if any(r["token"] == token for r in load_watchlist(cfg)):
        typer.echo(f"{token} is already on the watchlist.")
        return
    with http_client() as c:
        chk = check_board(c, ats, token)
    _print_check(company or token, chk)
    if chk.problem:  # a 404 or an empty board is never worth watching
        typer.echo(f"Not added: {chk.problem}.")
        raise typer.Exit(1)
    if not yes and not typer.confirm(f"Add {company or token}?", default=False):
        typer.echo("Not added.")
        return
    with path.open("a", newline="") as f:
        csv.writer(f).writerow([company or token, ats, token, notes])
    typer.echo(f"Added {company or token} ({ats}: {token}).")


@watch.command("check")
def watch_check() -> None:
    """Re-check every board on the watchlist. Reports only; remove rows with `watch remove`."""
    rows = load_watchlist(load_config())
    failed = 0
    with http_client() as c:
        for i, r in enumerate(rows):
            if i:
                time.sleep(0.3)  # be polite to the job boards' public APIs
            chk = check_board(c, r["ats"], r["token"])
            _print_check(r["company"], chk)
            failed += _status(chk) == "FAIL"
    typer.echo(f"{len(rows)} boards checked, {failed} failed.")
    if failed:
        raise typer.Exit(1)


@watch.command("remove")
def watch_remove(token: str) -> None:
    """Remove the row with this token, keeping the header and comment lines."""
    path = load_config().path("watchlist")
    lines = path.read_text().splitlines(keepends=True) if path.exists() else []

    def is_row(line: str) -> bool:
        if not line.strip() or line.startswith("#"):
            return False
        cells = next(csv.reader([line]))
        return len(cells) > 2 and cells[2] == token

    kept = [ln for ln in lines if not is_row(ln)]
    if len(kept) == len(lines):
        typer.echo(f"{token} is not on the watchlist.")
        raise typer.Exit(1)
    path.write_text("".join(kept))
    typer.echo(f"Removed {token}.")


@watch.command("list")
def watch_list() -> None:
    for r in load_watchlist(load_config()):
        typer.echo(f"{r['company']:<30} {r['ats']:<11} {r['token']:<24} {r.get('notes') or ''}")


@app.command()
def collect() -> None:
    """Fetch and store new roles without scoring them (handy for checking sources)."""
    cfg, store, _, _ = context(dry_run=True)
    jobs, errors = pipeline.collect_live(cfg)()
    new = sum(store.add_job(j) for j in jobs)
    typer.echo(f"{len(jobs)} roles fetched, {new} new.")
    for e in errors:
        typer.echo(f"  error: {e}")


@app.command()
def run(
    dry_run: bool = typer.Option(False, help="Fake model + console; no keys needed"),
    no_hn: bool = typer.Option(False, help="Skip the HN thread"),
    no_critic_model: bool = typer.Option(False, help="Rule checks only"),
) -> None:
    """The daily run: process yesterday's taps, collect, score, pick, draft, deliver."""
    cfg, store, llm, channel = context(dry_run)
    if dry_run:
        # Fake scores and picks in the real database would look like real results and start
        # real 30-day company cooldowns. (collect/add/mark also use context(dry_run=True), only
        # to skip the API key, and do write to the real database on purpose.)
        store = Store(":memory:")
        typer.echo("Dry run: fake model, throwaway in-memory database, nothing is saved.")
    act = _actions(cfg, store, llm, channel)
    try:
        taps = channel.process_updates(store, act)
    except Exception as e:  # a Telegram hiccup must never cost you today's picks
        typer.echo(f"could not read Telegram taps ({type(e).__name__}); continuing")
        taps = 0
    profile = load_profile(cfg)
    summary = pipeline.run(
        cfg,
        profile,
        store,
        llm,
        channel,
        pipeline.collect_live(cfg, not no_hn),
        fetch_page=None if dry_run else web.fetch_page,
        use_critic_model=not (dry_run or no_critic_model),
        # Fake scores in the real data/inbox/ would be read by /scout-daily as real ones.
        inbox_dir=Path(tempfile.mkdtemp()) if dry_run else None,
    )
    n = pipeline.run_followups(cfg, profile, store, llm, channel)
    try:
        channel.flush()  # the email digest goes out here, once, with every card from this run
    except Exception as e:  # picks are already saved; `scout mark` still works without it
        typer.echo(f"could not deliver the digest ({type(e).__name__}: {e})")
    typer.echo(
        f"taps processed {taps} | seen {summary['jobs_seen']} | new {summary['new_jobs']} | "
        f"scored {summary['candidates']} | picks {summary['picks']} | follow-ups {n} | "
        f"cost ${summary['cost_usd']}"
    )
    if cfg.draft_in_claude_code:
        where = "a throwaway folder (dry run)" if dry_run else "data/inbox/ for /scout-daily"
        typer.echo(
            f"{summary['exported']} scored roles written to {where} "
            "(draft_in_claude_code is on: no drafts or follow-ups from this model)."
        )
    if summary["errors"] != "[]":
        typer.echo(f"errors: {summary['errors']}")


@app.command()
def bot(poll_seconds: int = 30) -> None:
    """Keep listening for Telegram taps (run this on an always-on machine). Ctrl+C to stop."""
    cfg, store, llm, channel = context()
    act = _actions(cfg, store, llm, channel)
    typer.echo("Listening for taps...")
    backoff = 1
    while True:
        try:
            channel.process_updates(store, act, timeout=poll_seconds)
            backoff = 1
        except Exception as e:  # network blips: wait a bit longer each time, then retry
            typer.echo(f"poll failed ({type(e).__name__}); retrying in {backoff}s")
            time.sleep(backoff)
            backoff = min(backoff * 2, 300)
        time.sleep(1)


@app.command()
def add(url_or_text: str) -> None:
    """Add a role you found yourself (LinkedIn or X post, a friend's tip)."""
    cfg, store, llm, channel = context(dry_run=True)
    typer.echo(_actions(cfg, store, llm, channel)(0, "add", url_or_text))


@app.command()
def mark(pick_id: int, event: str) -> None:
    """Record what happened: sent, relevant, skipped, replied, interview, rejected..."""
    if event not in EVENTS:
        typer.echo(f"Unknown event. Use one of: {', '.join(EVENTS)}")
        raise typer.Exit(1)
    cfg, store, llm, channel = context(dry_run=True)
    reply = _actions(cfg, store, llm, channel)(pick_id, event, None)
    typer.echo(reply or f"#{pick_id}: {event}")
    if reply:
        raise typer.Exit(1)


@app.command()
def report(days: int = 7) -> None:
    """Reply rate, pick precision, cost and your most common gaps."""
    cfg = load_config()
    typer.echo(pipeline.weekly_report(Store(cfg.path("db")), days))


@app.command("email-digest")
def email_digest(path: Path) -> None:
    """Email a digest file (from /scout-daily or /scout-funded) to yourself only."""
    from scout.deliver import EmailDigest

    load_env()  # GMAIL_ADDRESS and GMAIL_APP_PASSWORD come from .env, like the other keys
    text = path.read_text(encoding="utf-8")
    # Subject = the file's first "# " heading, else its name.
    title = next((ln[2:] for ln in text.splitlines() if ln.startswith("# ")), path.stem)
    EmailDigest().send_document(title, text)
    typer.echo(f"Emailed {path} to your own address.")


@app.command("eval")
def eval_cmd(live: bool = typer.Option(False, help="Use the configured model")) -> None:
    """Run the golden-set evaluation in evals/."""
    from scout import evals

    if live:  # same setup as a real run: keys from .env, and refuse unpriced models
        load_env()
        check_prices(load_config())
    raise typer.Exit(evals.main(live=live))


def _actions(cfg: Config, store: Store, llm, channel):
    profile_cache: dict = {}

    def act(pid: int, action: str, payload: str | None):
        if "p" not in profile_cache:
            profile_cache["p"] = load_profile(cfg)
        return pipeline.handle_action(
            cfg, profile_cache["p"], store, llm, channel, pid, action, payload
        )

    return act


if __name__ == "__main__":
    app()
