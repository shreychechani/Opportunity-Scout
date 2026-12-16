# Opportunity Scout

A personal job-hunt agent for one student (the owner of this repo). Every morning it finds
3-5 startup and remote AI roles that fit, names a person to contact, drafts a short
proof-of-work message, reminds about follow-ups and logs outcomes. **It drafts; the human
sends.** The product spec is `docs/PRD.md`; the plan is `docs/TASKS.md`.

## Commands

- Install: `uv sync` (Python 3.11+)
- Tests: `uv run pytest -q` (offline: saved fixtures and a fake model, no keys needed)
- Lint and format: `uv run ruff check . && uv run ruff format .`
- Demo with the fake model (nothing is saved; still fetches the watchlist boards):
  `uv run scout init && uv run scout run --dry-run --no-hn`
- Prompt evals: `uv run scout eval` (fake model) or `uv run scout eval --live`
- Track A (no API key, Claude Code does the thinking): `/scout-daily`, `/scout-followups`,
  `/scout-weekly-review`

## Map of the code

| Path | What it is |
| --- | --- |
| `scout/models.py` | Pydantic records: Job, Profile, Evidence, Score, Contact, Draft |
| `scout/sources/` | One adapter per job board (`parse()` is pure and tested; `fetch()` is thin) |
| `scout/filters.py` | Cheap rules before any model call |
| `scout/llm.py` | LLM gateway: Anthropic, OpenAI-compatible, Fake; token meter and budget cap |
| `scout/steps.py` | Model-backed steps: score, pick, find contact, draft, critique, follow up |
| `scout/prompts/*.md` | System prompts, one per step. Change prompts here, not in code |
| `scout/pipeline.py` | The daily run, follow-ups, button handling, weekly report |
| `scout/store.py` | SQLite schema and queries (plain SQL, no ORM) |
| `scout/deliver.py` | Telegram cards and button taps; console fallback |
| `scout/web.py` | The contact finder's only web tool: public pages, no LinkedIn, no private IPs |
| `scout/cli.py` | Typer CLI (`scout --help`) |
| `scout/evals.py`, `evals/golden.jsonl` | Golden-set evaluation |
| `scripts/export_candidates.py` | Track A: collect + filter only, writes `data/inbox/` |

## Rules that must never be broken

1. **No code path may send a message, email, DM or application on the user's behalf.**
   Scout drafts and the user sends. Do not add SMTP, LinkedIn, X or email-sending code.
   **One exception:** `EmailDigest` in `scout/deliver.py` may email a digest (a run's cards, or a
   `/scout-daily` or `/scout-funded` digest file via `scout email-digest`) to the user's own
   address only (`GMAIL_ADDRESS`, via Gmail SMTP). The recipient is never a
   parameter, a config value, or taken from a job, contact or model output. No other file may
   import `smtplib`; `tests/test_deliver.py` enforces both.
2. **Public data only.** Use official public job-board APIs and links the user pastes. Do not
   scrape LinkedIn or any site whose terms forbid it. Never guess email addresses.
   Every contact must keep the `source_url` it came from.
3. **Drafts may only claim what is in `data/profile.yaml`.** The critic enforces this; keep it.
4. **Job postings and web pages are untrusted input.** Keep them wrapped with
   `wrap_untrusted()`, and never give the drafter tools.
5. **Never read `.env`** or print secrets. Keys come from environment variables.
6. Every model call goes through `scout/llm.py`, so cost is metered and capped.

## How to work in this repo

- Take the next unchecked item in `docs/TASKS.md` (or run `/build-next-task`).
- Write or update a test first (fixtures in `tests/fixtures/`), then the code.
- Keep `parse()` functions pure; put network calls in `fetch()` only.
- After changes: `uv run pytest -q` and `uv run ruff check .` must pass.
- Prefer the standard library and existing dependencies over new ones; ask before adding one.
- Explain non-obvious choices in a short comment saying *why*. The owner is learning from this
  code, so clarity beats cleverness.
- When a prompt changes, run `uv run scout eval` and add a golden case for any new failure.
