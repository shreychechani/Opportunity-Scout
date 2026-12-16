---
description: Weekly funding radar - find startups that raised seed to Series B in the last 7 days, watch their job boards, and draft "congrats + proof + can I help" notes for the rest
argument-hint: "[days to look back, default 7]"
---

Run the weekly funding radar. Look-back window: $ARGUMENTS days (use 7 if blank). Today's date
sets the tag `funded-YYYY-MM` (this month) and the output file
`data/digests/funded-YYYY-MM-DD.md` (today).

Rules for this command (from CLAUDE.md):
- Public sources only: web search results and the news articles themselves. Do **not** use
  Crunchbase, Tracxn, PitchBook, LinkedIn or YC's company directory: their terms forbid
  scraping. A company's own website and its public job board are fine.
- Never guess an email address. Name a person only if a page you read names them, and keep
  that page as the source link.
- **Never send anything.** Drafts go in the digest file; the user sends from their own account.

## 1. Find the rounds

Web-search the window for:
- Indian startup funding roundups (for example Inc42's "Funding Galore", Entrackr's weekly
  funding report, YourStory's funding roundup)
- global AI and dev-tool funding news (for example "AI startup raises seed", "Series A AI
  infrastructure", "developer tools raises")

Keep only rounds that are **seed to Series B**, at companies building **AI, ML, LLM tools,
agents, dev tools or AI infrastructure**, that **hire in India or remotely** (an India office or
team, Indian founders hiring locally, or remote roles open worldwide/APAC). Skip later rounds,
debt-only rounds and companies with no India/remote angle, noting why.

For each company record: name, round, amount, date, source link, one line on what they build.

## 2. Find the careers page

For each company, find its careers page from its own website (or a search result for it).
Sort it:
- **Greenhouse, Lever or Ashby board**: preview it without saving:
  `echo n | uv run scout watch add <board-url> --company "<Name>"`
  If it shows roles open to India (an Indian city, "India", APAC, worldwide), add it:
  `uv run scout watch add <board-url> --company "<Name>" --notes funded-YYYY-MM --yes`
  If it has no India/remote roles, skip it with that reason.
- **Another system** (Workday, Darwinbox, Keka, Zoho, Wellfound, own site...): append a row to
  `data/manual_watch.csv`: `company,system,careers_url,notes` with notes `funded-YYYY-MM`.
- **No open roles or no careers page yet**: go to step 3.

## 3. Draft for companies with no open roles yet

Write a short note following `.claude/skills/outreach-writing/SKILL.md`:
- Hook: congratulate them on the specific round and name one specific thing they build.
- Proof: one or two evidence items from `data/profile.yaml` closest to what they build, with
  the result and link exactly as written there.
- Ask: one small step, for example "Could I help with <specific thing> as an intern from
  January?" or "Could I send a 2-minute demo?"
- At most 120 words. Address the founder named in the funding article if there is one
  ("Hi <first name>"), else "Hi".

**Check every email address before it goes in the digest.** For each one:
1. Re-read its `source_url` and confirm the exact address is visible there (in the text, or as a
   visible link), and note the label it sits under. Not visible, or only in metadata: drop it.
2. Run `dig +short MX <domain>`. No mail server: drop the address and say so.
   Also drop any address marked `bounced` in `data/tracker.csv`, and say so; use the next
   address the page shows, or the board's apply form.
3. In the digest, write: the address, its label in quotes, the source link, "MX ok", and every
   other address that page shows. Flag anything that is not a jobs address (support, sales).
   This checks that the domain takes mail; it cannot prove the mailbox exists. Never test a
   mailbox by sending to it.

Then run the **draft-critic** subagent on each draft. If it fails, rewrite once with its
feedback. If it fails again, keep it and mark it "needs your edit".

## 4. Write the digest

Write `data/digests/funded-YYYY-MM-DD.md` with one section per company:
name, round, amount, date, source link, what they build, careers page (URL or "none found"),
what was done (added / manual / drafted / skipped) and, for drafts, the person, where their
name came from, and the draft.

## 5. Finish with three lists

- **Added to the watchlist**: company (ATS) and India/remote roles seen
- **Drafted for**: company, person, and the digest section
- **Skipped**: company and the reason (round too late, no India/remote angle, not AI/dev
  tools, board had no relevant roles, ...)

Then email the digest to the user's own address:
`uv run scout email-digest data/digests/funded-YYYY-MM-DD.md` (if it fails, say so; the file
is still there). Finish with one line: the path of the digest file, and a reminder that
nothing was sent to anyone but the user.
