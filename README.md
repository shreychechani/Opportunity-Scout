# Opportunity Scout

A personal job-hunt agent. Every morning it finds 3-5 startup and remote AI roles that fit
you, names the person to contact, drafts a short message built on your real projects,
reminds you to follow up and learns which messages get replies.

**It drafts. You send.** Nothing in this repo sends a message for you.

## Two ways to run it

| | Track A: Claude Code does the thinking | Track B: the Python app |
| --- | --- | --- |
| Start | Day one | After Phase 1 setup |
| Model calls | Your Claude Code plan | Anthropic API (about $1-3 a month) |
| Runs | When you type `/scout-daily` | On a schedule, cards on Telegram |
| Tracking | `data/tracker.csv` | SQLite, buttons, `scout report` |

## Quick start

```bash
# 1. Install uv (https://docs.astral.sh/uv/) then:
uv sync
uv run pytest -q                 # all tests pass offline

# 2. Create your files
uv run scout init                # data/config.yaml, profile.yaml, watchlist.csv, .env
#    edit data/profile.yaml: every `proof` line needs something checkable, ideally a number
uv run scout watch add https://jobs.lever.co/<company>     # repeat for 80-150 companies

# 3a. Track A, inside Claude Code
claude
> /scout-daily

# 3b. Track B, the app
uv run scout run --dry-run       # fake model + console, no keys needed, nothing saved
#    put ANTHROPIC_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID in .env, then:
uv run scout run                 # the real daily run
uv run scout report              # reply rate, precision, cost, gaps
```

## What is in the kit

```
CLAUDE.md                    project memory for Claude Code: map, rules, how to work
.claude/
  settings.json              permissions + hooks
  hooks/format.sh            formats Python after every edit
  hooks/guard.py             blocks touching .env, dumping secrets, force-push, sending code
  agents/                    job-scorer, contact-finder, outreach-drafter, draft-critic,
                             test-writer, code-reviewer
  commands/                  /scout-daily, /scout-followups, /scout-weekly-review,
                             /build-next-task
  skills/                    outreach-writing, fit-scoring
.mcp.json                    Context7 (library docs), Firecrawl (optional web search)
docs/                        PRD, ARCHITECTURE, TASKS (your build plan), LEARNING
scout/                       the Python package (see CLAUDE.md for the map)
scripts/export_candidates.py Track A: collect + filter only
evals/golden.jsonl           golden set for `scout eval`
tests/                       offline tests with saved fixtures
.github/workflows/daily.yml  optional scheduled run
```

## Rules this project keeps

1. It never sends anything on your behalf.
2. It uses official public job-board APIs and links you paste. No LinkedIn scraping, no
   guessed emails; every contact shows where it was found.
3. Drafts only claim what is in your profile. A critic checks this.
4. Job posts are treated as untrusted text.
5. A daily budget caps model spend.

## Status

Built and tested offline on 12 Dec 2026: the tests pass with saved fixtures and a fake model.
The live job-board APIs, the Anthropic API, Telegram and the GitHub API were not called during
the build. `docs/TASKS.md` starts by checking each of them.
