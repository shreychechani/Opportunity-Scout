---
description: Track A daily run inside Claude Code - collect, score, pick, find contacts, draft, check, and write today's digest
argument-hint: "[number of picks, default 3]"
---

Run today's Opportunity Scout loop. Picks wanted: $ARGUMENTS (use 3 if this is blank).

1. If `data/inbox/<today>-scored.json` exists, `scout run` already scored today's roles on
   the free model (`draft_in_claude_code: true`). Read it: each row has the role, `fit`,
   `why_fit` and `missing`, best first. Skip to step 3.
   Otherwise run `uv run python scripts/export_candidates.py` (collects from the watchlist
   and HN, removes duplicates and applies the hard filters; no model calls). It prints the
   path of today's inbox file in `data/inbox/`.
2. Delegate scoring to the **job-scorer** subagent in batches of 20 candidates. Collect all
   scores.
3. Pick the top roles by fit (minimum 60), at most one per company, skipping any company that
   appears in `data/tracker.csv` in the last 30 days.
4. For each pick, run the **contact-finder** subagent (picks can run in parallel).
5. Give each pick an ask style, alternating `demo-ask` and `question-ask`. Start with
   whichever style has fewer rows in `data/tracker.csv` (`demo-ask` on a tie), so the two
   groups stay even for the January comparison. For each pick, run **outreach-drafter** with
   its style, then **draft-critic**. If the critic fails it,
   send the problems back to outreach-drafter once. If it fails again, keep it but mark
   "needs your edit".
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

6. Write `data/digests/<today>.md` with one section per pick: role and link, fit score,
   why you fit, what's missing, contact (with source link and confidence), the ask style and
   the draft.
7. Append one row per pick to `data/tracker.csv` (create it with the header
   `date,company,title,url,contact,channel,fit,style,status,sent_on,outcome` if missing), with
   status `drafted` and its `style`.
8. Email the digest to the user (their own address only):
   `uv run scout email-digest data/digests/<today>.md`. If it fails (no Gmail keys yet), say so
   and go on; the file is still there.
9. Finish with a 3-line summary: how many roles were seen, scored and picked, and the path of
   the digest, then what to mark in `data/tracker.csv`.

Never send anything to anyone else: the only email is the digest to the user's own address.
The user edits and sends each message themselves, then updates
`data/tracker.csv` (status `sent`, `sent_on` date) or runs `/scout-followups`.
