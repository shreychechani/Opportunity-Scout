# Tasks

Work top to bottom. Each task says what "done" means. Under each finished task, add one line:
**What I learned:** the key idea in your own words. `/build-next-task` does this for you.

## Already in the kit (working, tested offline)

- [x] Models, config loading, SQLite store with events (`scout/models.py`, `config.py`, `store.py`)
- [x] Greenhouse, Lever, Ashby and HN adapters with fixture tests (`scout/sources/`)
- [x] Hard filters (`scout/filters.py`)
- [x] LLM gateway with Anthropic, OpenAI-compatible and fake providers, token meter and budget cap
- [x] Score, pick, contact (posting fallback + bounded agent), draft, critic, follow-up (`scout/steps.py`)
- [x] Daily run, follow-ups, button handling, weekly report (`scout/pipeline.py`)
- [x] Telegram cards and polling; console fallback (`scout/deliver.py`)
- [x] CLI: init, profile-build, watch add/list, collect, run, bot, add, mark, report, eval
- [x] Golden-set eval harness (`scout/evals.py`, `evals/golden.jsonl`)
- [x] Claude Code setup: CLAUDE.md, subagents, commands, skills, hooks, MCP config
- [x] Failure-path hardening from a code review: per-pick errors, budget mid-run, Telegram
      retries, grounded contacts, safe fetch tool, unpriced-model check (`tests/test_robustness.py`)

None of the live paths (real job boards, Anthropic API, Telegram, GitHub API) were run when
the kit was built, because the build machine had no network access to them. Phase 0 and 1
start by checking each one.

## Phase 0: Track A in Claude Code (13-19 Dec)

- [x] Install `uv`, run `uv sync`, then `uv run pytest -q`. Done: all tests pass.
      (12 Dec 2026: uv 0.13.10, Python 3.14.7 in `.venv`; 31 passed in 0.2 s; ruff clean.)
      **What I learned:** `uv sync` builds a private `.venv` from the exact versions pinned in
      `uv.lock`, so my machine runs the same libraries the kit was built with. The tests pass
      with no network or API key because each adapter's `parse()` reads saved JSON from
      `tests/fixtures/` and the model is a fake, which means these tests don't yet prove the
      live job-board APIs work. That's step 4.
- [x] `uv run scout init`. Fill in `data/profile.yaml`: every `proof` line gets something a
      stranger can check, ideally a number. Done: no "TODO" left.
      (12 Dec 2026: 5 evidence items: EY/Taxmann.AI, Veloce/Reprompt, Ravel, recon-agent,
      Ravel Security Room. Numbers taken only from my answers, my portfolio and my READMEs.
      Left open on purpose: EY result number; whether recon-agent and Security Room were
      team builds; GEPA = DSPy's or my own. `scout init` first failed with "No module named
      'scout'": iCloud Desktop marks `.venv` hidden and Python skips hidden `.pth` files.
      Workaround `chflags -R nohidden .venv`; real fix is moving the project off ~/Desktop.)
      **What I learned:** the profile is the only list of facts a draft may claim, so a vague
      or wrong proof line becomes a vague or wrong message to a stranger. Numbers copied with
      their limits ("on 2 labelled repos", "synthetic data") survive a hiring engineer
      checking the repo.
- [x] Build the watchlist with `uv run scout watch add <careers-url>`. Start with companies
      you already pitched (CodeRabbit, Sarvam, AuxoAI, Simplismart...) and add Indian AI
      startups and remote AI companies until you have 80-150. Done: `scout watch list` shows them.
      (12 Dec 2026: `watch add` now fetches the board first, shows count + 3 samples, refuses
      404/empty boards and asks before saving; new `watch check` and `watch remove`. Boards
      Scout can't read go in `data/manual_watch.csv`. Rejected look-alike boards: greenhouse
      `nurix` = Nurix Therapeutics, lever `hevo` = a power-electronics firm, lever `cred` =
      lending ops only. Lever tokens are case-sensitive: `Sprinto`, not `sprinto`.)
      Result: 77 validated boards (just under the 80 target; more come weekly from
      `/scout-funded`), 24 companies in `data/manual_watch.csv`.
      **What I learned:** a board token is a guess until you fetch it: names collide (nurix,
      hevo), tokens can be case-sensitive (Lever), and "Remote" on a posting usually means
      US-only, so check the locations, not just the job count.
- [x] YC companies as a source (12 Dec 2026). YC's Terms of Use forbid scraping and its
      robots.txt blocks `/companies?*`, so Scout never reads YC's site. Instead: HN's official
      API (`/v0/jobstories`, and "(YC ..)" posts in Who-is-hiring), plus YC mentions inside
      job descriptions from the public ATS APIs, plus companies the owner pastes after browsing
      YC by hand. Result: 6 boards tagged `yc` (Bolna, Emergent, Deepgram, AiPrise, Firstwork,
      Prodigal); the HN job posts gave none with India roles this month.
      **What I learned:** "public" is not the same as "allowed": a page anyone can open can still
      forbid robots in its terms, so check the terms and robots.txt before automating, and look
      for an official API (HN has one) that gives the same signal legally.
- [x] Open question: `.claude/agents/contact-finder.md` allowed fetching "its YC company page",
      which YC's terms forbid for automated tools. (16 Dec 2026: removed from the agent and
      `scout/prompts/contact.md`, and `scout/web.py` now refuses ycombinator.com like LinkedIn,
      so Track B can't fetch it even if a model tries. The old refusal message even pointed the
      model at the YC page.)
      **What I learned:** a rule in a prompt is a request; a check in code is a guarantee.
      Put the hard rules (terms of use, privacy) in code and keep prompts for judgement.
- [x] `/scout-funded` written (`.claude/commands/scout-funded.md`): weekly funding radar from
      news search; adds Greenhouse/Lever/Ashby boards with `--notes funded-YYYY-MM`, other
      systems to `data/manual_watch.csv`, drafts "congrats + proof + can I help" notes for
      companies with no roles to `data/digests/funded-<date>.md`. Never sends.
      **What I learned:** a slash command is just a prompt file Claude Code loads at start-up;
      it only exists in sessions started inside this folder, and "weekly" means I run it each
      Monday (or later schedule `claude -p "/scout-funded"` myself).
- [x] Run `/scout-funded` for the first time (16 Dec 2026: 2 drafted, 1 manual watch) (needs a session started in this folder).
- [x] `uv run scout collect`. Done: roles arrive from every ATS type; fix any adapter that
      errors. Save one real response per ATS into `tests/fixtures/` and make the tests pass on it.
      Known gaps to check: Lever's docs do not list `createdAt`, and Greenhouse's list endpoint
      may omit `first_published` and `company_name`; the parsers fall back when they are missing.
      (12 Dec 2026: first live run, 0 adapter errors: 77 boards + HN, 4,130 roles in ~45 s;
      a rerun adds 0 duplicates. All three "known gaps" were fine live: every Lever job had
      `createdAt`, every Greenhouse job `first_published` and `company_name`. Real bugs found
      instead: (1) the Lever adapter dropped the `lists` section (Requirements and
      Responsibilities), about 2/3 of each posting, and missed postings that only have HTML;
      (2) Greenhouse's `company_name` ("Razorpay Software Private Limited") overrode the
      watchlist name, which breaks cooldowns, the critic's company check and dedupe. Both
      fixed test-first; real responses saved as `tests/fixtures/*_live.json`; 47 tests pass.
      Only 76 of 4,086 roles pass the hard filters, mostly the 7-day freshness rule.
      One transient ReadTimeout (Glean, HN) on one run; logged and skipped as designed.)
      **What I learned:** "no errors" is not "correct data". The bugs only showed up when I
      measured the stored rows (description lengths, company names), not in the error log.
- [ ] Run `/scout-daily` in Claude Code each morning for 5 days. Send the messages you like
      yourself, and update `data/tracker.csv`. Done: 5 digests in `data/digests/`.
- [ ] Learning check: in your own words, explain why the filter step runs before any model call.

## Phase 1: Python MVP (15-31 Dec)

- [x] Fix: `scout run --dry-run` wrote fake scores and picks into the real `data/scout.db`
      (labelled with real model names, starting real 30-day cooldowns). It now uses a
      throwaway in-memory database; `collect`, `add` and `mark` still save. (13 Dec 2026)
      **What I learned:** a "dry run" has to be dry everywhere, including storage. One flag
      (`dry_run`) was doing two jobs ("no API key" and "pretend"), which hid the bug.

- [x] Track B on a free model (16 Dec 2026): Groq's free tier (`openai/gpt-oss-120b`) gets
      6/6 score bands but weaker drafts, so `draft_in_claude_code: true` makes `scout run`
      score only and write `data/inbox/<date>-scored.json`; `/scout-daily` drafts from it.
      **What I learned:** a cheap model is fine for a judgement with a rubric (scoring);
      the step whose output a stranger reads (the draft) is where quality pays.

- [ ] Get an Anthropic API key, set a monthly spend limit in the Console, and put the key in
      `.env`. Done: `uv run scout eval --live` runs.
      **Skipped for January** (decided 16 Dec 2026): no paid API this month; Track B is on Groq.
- [ ] Tune prompts until `scout eval --live` gives 6/6 score bands and >= 80% drafts passing,
      **on Groq** (`openai/gpt-oss-120b`). Done: numbers written under this task.
      Drafts you send come from Claude Code in this mode, so the Groq draft number checks the
      prompt, not the messages you send.
- [x] ~~Create a Telegram bot~~ **Dropped** (16 Dec 2026): email only. `delivery.channel: email`
      sends `scout run`'s cards to your own address, and `/scout-daily` and `/scout-funded` end
      with `scout email-digest <file>`. Done when the first digest arrives in your inbox.
- [x] ~~`scout profile-build`~~ **Not needed** (16 Dec 2026): the profile has 6 evidence items
      (ev1-ev6) and that is enough. No Ravel wiki item.
- [ ] Schedule the daily run. Laptop (Linux/macOS, timezone IST):
      `45 6 * * * cd ~/opportunity-scout && ~/.local/bin/uv run scout run >> data/cron.log 2>&1`
      (Windows: Task Scheduler running the same command). Or use
      `.github/workflows/daily.yml` in a **private** repo (check the action versions first).
      Done: 3 mornings in a row without you starting it.
      Your line (16 Dec 2026; add with `crontab -e` after 3 manual mornings; cron uses the
      Mac's clock, which must be on IST; a sleeping Mac skips the job, and `/scout-daily`
      still works later from the inbox file):
      `45 6 * * * cd /Users/shreychechani/code/opportunity-scout && /Library/Frameworks/Python.framework/Versions/3.14/bin/uv run scout run --no-hn >> data/cron.log 2>&1`
- [ ] Test the contact finder on 10 real picks. Done: write down how many named the right
      person, and tighten `scout/prompts/contact.md` if fewer than 6 did.
      Progress (4/10): 16 Dec Taskdesk (hiring inboxes, right); 17 Dec Enterpret, Wayground,
      Hevo (no public hiring email; all three correctly fell back to the apply form, refused
      a press inbox, and flagged Hevo's careers@ text whose link opens marketing@).
- [ ] Add 10 golden cases from real roles you judged by hand (5 good fits, 5 bad).
- [x] Add a `style` tag to drafts (for example `demo-ask` vs `question-ask`) and show it in
      the weekly report, so January can compare two message styles.
      (12 Dec 2026: Scout assigns `demo-ask` / `question-ask` in rotation (`steps.next_style`),
      the drafter is told which one; `drafts.style` column (old databases migrate on open);
      `scout report` shows reply rate per style; Track A writes a `style` column in
      `data/tracker.csv`. 51 tests; `scout eval` 6/6 bands, 3/3 drafts pass.)
      **What I learned:** for a fair comparison the program, not the model, must choose the
      style: if the model chose, it would pick by job type, and I'd be comparing job types.
      With ~15 messages per style the difference can still be luck, so read it as a hint.
- [ ] Learning: add prompt caching (`cache_control`) to the profile block in scoring and
      measure the cost change in `runs`.
- [ ] FR13: score with the Message Batches API (half price). Done: scoring cost per run
      roughly halves.

## Phase 2: Run and measure (January 2027)

- [ ] Use Scout every morning. Aim for 8-10 sent messages a week.
- [ ] Run `/scout-weekly-review` every Sunday. Done: 4 reviews.
- [ ] Gate 1 decision on 31 Jan: reply rate >= 15% over 30+ messages? Write the numbers and
      the decision here.

## Phase 3: Ten students, free (February 2027, only if Gate 1 passes)

- [ ] Multi-user: one folder per user (`users/<name>/` with profile, watchlist, db).
- [ ] Onboarding from a public GitHub profile alone, with resume optional.
- [ ] Same-opening cap: at most 3 users get the same role on the same day.
- [ ] `scout delete-me`: removes a user's folder and data.
- [ ] A one-page privacy note: what is stored, where, and who sees it.
- [ ] Gate 2: at least 3 of 10 students get a reply and say they would pay.
