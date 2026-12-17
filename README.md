<div align="center">

# Opportunity Scout

**A personal job-hunt agent for students. Every morning it finds 3-5 startup and remote AI roles that fit you, names the person to write to, and drafts a short proof-of-work message built only from things you have actually done.**

**It drafts. You send.**

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![uv](https://img.shields.io/badge/packaged%20with-uv-DE5FE9)](https://docs.astral.sh/uv/)
[![Ruff](https://img.shields.io/badge/lint-ruff-D7FF64)](https://docs.astral.sh/ruff/)
[![Offline tests](https://img.shields.io/badge/tests-offline%2C%20no%20keys-2EA44F)](#development)
[![Never sends for you](https://img.shields.io/badge/outreach-drafts%20only-informational)](#guardrails)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow)](LICENSE)

[How it works](#how-it-works) · [Quick start](#quick-start) · [Use it yourself](#use-it-yourself) · [Daily use](#daily-use) · [Guardrails](#guardrails) · [Evaluation](#evaluation) · [Roadmap](#roadmap)

</div>

---

## Why

Applying through a careers form rarely gets a student noticed by a startup. A short note to the right person, pointing at something you built that matches their work, often does. That note takes an hour to get right: find the role, judge whether you fit, find who to write to, find their real address, and write something specific and true.

Scout does the legwork and leaves the judgement to you:

- **Finds roles** from the official public APIs of the company boards you watch (Greenhouse, Lever, Ashby), the monthly Hacker News *Who is hiring?* thread, startups that raised money this week, and links you paste.
- **Scores fit** against your profile with a strict rubric, after cheap rules have thrown out what can't fit (wrong level, wrong place, off-topic).
- **Names a person** from public pages only, and only gives you an email address that is visible on a page it can link to.
- **Drafts a short message** (at most 120 words: hook, proof, ask) that may only claim what is in your profile, and a second model checks it before you see it.
- **Keeps you honest about results**: a tracker, follow-up reminders after 5 days, and a weekly review of reply rate and skill gaps.

Nothing is sent for you. The only email Scout ever sends is your own morning digest, to your own address.

## How it works

```mermaid
flowchart LR
    subgraph Sources["Public sources"]
        B["Company boards<br/>Greenhouse · Lever · Ashby"]
        H["HN: Who is hiring?"]
        F["Funding news<br/>(weekly radar)"]
        M["Links you paste"]
    end
    Sources --> R["Rules<br/>level · place · topic<br/>(no model)"]
    R --> S["Score<br/>fit rubric 0-100"]
    S --> P["Pick<br/>top 3-5, one per company,<br/>30-day cooldown"]
    P --> C["Contact<br/>public pages only,<br/>visible address + MX check"]
    C --> D["Draft<br/>profile-only claims"]
    D --> K{"Critic<br/>rules + model"}
    K -- "fails: one rewrite" --> D
    K -- "passes" --> E["Digest<br/>emailed to you"]
    E --> Y(["You edit and send"])
    Y --> T["Tracker → follow-ups<br/>→ weekly review"]
```

A few design choices worth knowing:

- **Rules before models.** Most of the ~3,400 open roles collected from an 81-company watchlist are dropped by plain rules before any model call, so a run costs cents, or nothing on a free tier.
- **Untrusted input stays data.** Job postings and web pages are wrapped and labelled as untrusted text, and the drafter has no tools, so a posting that says "ignore your instructions" can't steer it.
- **Every model call goes through one gateway** (`scout/llm.py`) that meters tokens and stops at a daily budget.
- **Prompts live in files** (`scout/prompts/*.md`), not in code, and every change is checked against a golden set.

More in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Three ways to run it

| | **Hybrid** (recommended) | **Claude Code only** | **App only** |
| --- | --- | --- | --- |
| Collect + filter | `scout run` | `scripts/export_candidates.py` | `scout run` |
| Score | Free model via an OpenAI-compatible API (e.g. Groq) | Claude Code subagent | Anthropic or any OpenAI-compatible API |
| Contact, draft, critic | Claude Code (`/scout-daily`) | Claude Code (`/scout-daily`) | The app |
| Cost | $0 API + your Claude Code plan | Your Claude Code plan | About $1-3 a month on Anthropic |
| Setting | `draft_in_claude_code: true` | none | `draft_in_claude_code: false` |

## Quick start

**Requirements:** Python 3.11+, [uv](https://docs.astral.sh/uv/), and for the hybrid setup [Claude Code](https://claude.com/claude-code) plus a free [Groq](https://console.groq.com/) key.

```bash
git clone https://github.com/shreychechani/Opportunity-Scout.git
cd Opportunity-Scout
uv sync --all-extras            # includes the client for OpenAI-compatible providers (Groq)
uv run pytest -q                # every test runs offline: saved fixtures and a fake model

uv run scout init               # creates data/config.yaml, profile.yaml, watchlist.csv and .env
```

**1. Write your profile** in `data/profile.yaml`. Each evidence item needs a `proof` line a stranger could check, ideally with a number and a link. Drafts can only use what is written here, so this file is the ceiling on every message.

```yaml
evidence:
  - id: ev1
    title: Ravel, reachability triage for Python security scanners (team project; say "we")
    proof: "On 2 labelled repos it cut 60 raw warnings to 7, all 7 real bugs: 100% precision."
    link: https://github.com/you/ravel
    skills: [static analysis, call graphs, Python]
```

**2. Build a watchlist** of companies you'd like to work for. Scout detects the board type from the URL:

```bash
uv run scout watch add https://jobs.ashbyhq.com/<company>
uv run scout watch add https://boards.greenhouse.io/<company>
uv run scout watch add https://jobs.lever.co/<company>
```

**3. Try it with no keys.** The dry run uses a fake model and a throwaway database, so nothing is saved:

```bash
uv run scout run --dry-run --no-hn
```

**4. Add your keys** to `.env` (only the ones you use):

```bash
GROQ_API_KEY=...               # scoring on Groq's free tier (set openai_api_key_env: GROQ_API_KEY)
ANTHROPIC_API_KEY=...          # if you run the app on Anthropic instead
GMAIL_ADDRESS=you@gmail.com    # your morning digest goes here, and only here
GMAIL_APP_PASSWORD=...         # a Gmail app password (needs 2-Step Verification)
```

For the hybrid setup, set `provider: openai_compat`, `openai_base_url: https://api.groq.com/openai/v1`, `openai_model: openai/gpt-oss-120b`, `draft_in_claude_code: true` and `delivery.channel: email` in `data/config.yaml`.

## Use it yourself

Scout is a single-user tool: you run your own copy, with your own profile, keys and data. Nothing is shared between copies, and your `data/` folder (profile, tracker, database, digests) is in `.gitignore`, so it never leaves your laptop.

**1. Fork, clone and check it runs** (about 5 minutes)

Fork this repo on GitHub (the **Fork** button), then:

```bash
git clone https://github.com/<your-username>/Opportunity-Scout.git
cd Opportunity-Scout
uv sync --all-extras            # use --all-extras: a plain `uv sync` drops the Groq client
uv run pytest -q                # all offline; if this passes, your setup works
uv run scout init               # copies the example config, profile and watchlist into data/
```

**2. Replace the profile with yours** (30-60 minutes, the step that matters most)

`data/profile.yaml` starts as a copy of the author's real profile, as an example of the level of detail that works. Replace every line of it with your own. For a first draft from your resume and GitHub (needs a model key, step 5):

```bash
uv run scout profile-build --resume resume.pdf --github <your-username>
```

It keeps your old file as `profile.yaml.bak`. Then go through the result line by line and fix anything that isn't exactly true:

- `name`, `headline`, `links`, `skills`, and `targets` (roles, locations, start month).
- **Evidence:** 4-6 things you built or did. Each one needs a `proof` line a stranger could check, ideally with a number and a link ("cut 60 warnings to 7, all real bugs", not "worked on static analysis").
- Mark team projects as team work; drafts will then say "we".

Scores, the "why you fit" line and every draft come from this file. The critic rejects any claim that isn't in it, so a thin profile gives you thin messages.

**3. Set where you want to work**

In `data/config.yaml`, change `filters.locations_allow` to your cities or countries (the example is set for India and remote). Leave `remote` in if you want remote roles.

**4. Build your watchlist**

`data/watchlist.csv` starts with the author's ~80 AI and dev-tool companies. Keep the ones you like, delete the rest, and add your own:

```bash
uv run scout watch add https://jobs.lever.co/<company>
```

Only Greenhouse, Lever and Ashby boards are supported. A company on another job board can't go on the watchlist, but `scout add <url>` still adds a single role from it.

**5. Choose how to run it** (see [Three ways to run it](#three-ways-to-run-it))

- **Free:** a free [Groq](https://console.groq.com/) key scores the roles, and Claude Code drafts the messages. The free tier scores about 25-50 roles a day; when it runs out, the run stops and keeps what it has scored.
- **Claude Code only:** no API key needed at all.
- **App only:** an Anthropic key (about $1-3 a month).

Put the keys you use in `.env` (see [Quick start](#quick-start), step 4) and try a dry run first: `uv run scout run --dry-run --no-hn`.

**6. Your first morning:** follow [Daily use](#daily-use) below.

**What's set up for the author, not for you:**

- `/scout-funded` looks for Indian funding news and India-or-remote roles. Edit `.claude/commands/scout-funded.md` if you're elsewhere.
- The calibration examples in `.claude/skills/fit-scoring/SKILL.md` describe an AI-engineering student. They still work for other software roles; rewrite them if you target something quite different.
- The golden set in `evals/` was judged against the author's profile. Add your own cases as you go.

**Keeping your fork up to date:** click **Sync fork** on GitHub, then `git pull`. Your personal files are in `data/` and aren't tracked, so updates never overwrite them.

## Daily use

```bash
uv run scout run --no-hn        # collect, filter, score on the free model → data/inbox/
claude                          # then, inside Claude Code:
> /scout-daily                  # pick, find contacts, draft, critique, email you the digest
```

You get one email with each pick: the role and link, why it fits, what you're missing, the contact with the page where their address appears, and the draft. Send the ones you like from your own account, then record it:

```bash
uv run scout mark <id> sent     # or for Claude Code picks, set status in data/tracker.csv
```

| Command | What it does |
| --- | --- |
| `/scout-daily` | The morning run inside Claude Code: picks, contacts, drafts, critic, digest |
| `/scout-followups` | Drafts a follow-up for messages unanswered after 5 days; marks 14-day silences as ghosted |
| `/scout-funded` | Weekly radar: seed-to-Series-B AI startups that just raised and hire in India or remotely |
| `/scout-weekly-review` | Reply rate, what worked, your most common skill gap, and one project to close it |
| `scout add <url>` | Add a role you found yourself (a post, a friend's tip) |
| `scout report` | Reply rate, pick precision, model cost, common gaps |
| `scout eval [--live]` | Run the golden set (fake model offline, or your configured model) |
| `scout email-digest <file>` | Email a digest file to yourself |

Run it every morning with cron (a sleeping laptop skips the job; `/scout-daily` still works later from the inbox file):

```cron
45 6 * * * cd /path/to/Opportunity-Scout && /path/to/uv run scout run --no-hn >> data/cron.log 2>&1
```

## Guardrails

These rules are written into [`CLAUDE.md`](CLAUDE.md), enforced in code, and covered by tests.

| Rule | How it is kept |
| --- | --- |
| **Never sends on your behalf.** | No code sends messages, applications or DMs. The one exception, your own digest, can only go to `GMAIL_ADDRESS`: the sender takes no recipient argument, and a test fails if any other file uses the SMTP library. |
| **Public data only.** | Official job-board APIs, HN via its public API, pages you paste. No LinkedIn scraping, and no `ycombinator.com` (its terms forbid automated access). |
| **No guessed addresses.** | An email counts only if it is visible on a page (text or a visible link), never from hidden metadata. Each one comes with its label, every other address on the page, and a mail-server (MX) check. Bounced addresses are never offered again. |
| **Drafts claim only what's in your profile.** | Results must use your profile's own words and numbers; team projects must say "we". A rule check and a model critic both review every draft. |
| **Job posts are untrusted.** | Wrapped as data before any model sees them; the drafter has no tools. |
| **Spend is capped.** | Every call is metered; a run stops at `daily_budget_usd`. |

Claude Code also runs a hook ([`.claude/hooks/guard.py`](.claude/hooks/guard.py)) that blocks reading `.env`, printing secrets, force-pushing and any mail-sending command from the shell.

## Evaluation

`scout eval` runs a golden set in [`evals/golden.jsonl`](evals/golden.jsonl):

- **16 scoring cases**: 6 synthetic, plus 10 real postings from a live run, judged by hand (5 fits, 5 misfits). The real ones include the cases that caught bugs: remote roles limited to one country, and posts that list several roles at once.
- **3 critic cases** from real drafts: the critic must fail a draft that claims a team project as solo work, fail one with an invented result, and pass the approved version.

Offline, the eval checks that the pipeline runs end to end with a fake model. `--live` measures the real model:

| `scout eval --live` on Groq `gpt-oss-120b` | Score bands | Drafts passing critic | Critic verdicts |
| --- | --- | --- | --- |
| Before prompt tuning (16 Dec 2026) | 13/16 | 3/8 | 2/3 |
| Target | 16/16 | ≥ 80% | 3/3 |

Add a golden case whenever Scout gets something wrong in real use, and run the eval after every prompt change.

## Project layout

```
scout/
  sources/        one adapter per board: pure parse() (tested), thin fetch()
  filters.py      cheap rules before any model call
  llm.py          model gateway: Anthropic, OpenAI-compatible, fake; metering and budget
  steps.py        score, pick, contact, draft, critique, follow-up
  prompts/        one system prompt per step
  pipeline.py     the daily run, follow-ups, weekly report
  store.py        SQLite, plain SQL
  deliver.py      email digest (to you only), console, Telegram
  web.py          the contact finder's only web tool: public pages, no LinkedIn, no private IPs
  cli.py          `scout --help`
.claude/          Claude Code setup: subagents, slash commands, skills, guard hooks
evals/            golden set
tests/            offline tests with saved API fixtures and a fake model
docs/             PRD, architecture, build plan, learning notes
```

## Development

```bash
uv run pytest -q                        # offline: no network, no keys
uv run ruff check . && uv run ruff format .
uv run scout eval                       # after any prompt change; add --live for real numbers
```

The build plan is [`docs/TASKS.md`](docs/TASKS.md). This repo is set up for [Claude Code](https://claude.com/claude-code): `CLAUDE.md` holds the map and the rules, and `/build-next-task` takes the next unchecked task test-first.

## Roadmap

Scout is built to prove itself on one person before anyone else uses it.

- [x] **Phase 1, build** (Dec 2026): sources, filters, scoring, contacts, drafts, critic, digest, evals
- [ ] **Phase 2, measure** (Jan 2027): daily use, 30+ messages sent. **Gate 1:** a reply rate of at least 15%
- [ ] **Phase 3, ten students** (Feb 2027, only if Gate 1 passes): one folder per user, onboarding from a GitHub profile, a cap so no more than 3 students get the same role on the same day, `scout delete-me`, a privacy note. **Gate 2:** 3 of 10 get a reply and would pay

## Status

Personal project, in daily use by its author since December 2026. Anyone can run their own copy today (see [Use it yourself](#use-it-yourself)). A shared, multi-user version is on the roadmap, after Gate 1.

## License

MIT: see [LICENSE](LICENSE). You may use, change and share the code freely; keep the copyright notice.
