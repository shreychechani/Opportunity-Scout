---
description: Weekly review - reply rate, what worked, the most common skill gap, and one project to close it
---

If `data/scout.db` exists, run `uv run scout report --days 7` and use its numbers. Otherwise
read `data/tracker.csv`.

Then write a short review:
1. Messages sent, replies, interviews, and the all-time reply rate against Gate 1
   (at least 15% over 30+ messages; the baseline was about 5%).
2. Reply rate per ask style (`style` column: `demo-ask` vs `question-ask`), with counts. Say
   plainly that with fewer than about 15 sent per style the difference may be luck.
3. What the replied-to messages have in common (hook type, evidence cited, contact role,
   company size), and what the silent ones have in common. Be specific; quote lines.
4. The most common item in "missing" across this week's picks, and one small project
   (2-4 evenings) that would show it, with a one-paragraph spec.
5. One change to try next week (a filter, a watchlist addition, a message style), stated
   as a test: what changes and what number should move.

If any message got a reply, add it to `data/examples.md` under a dated heading, so future
drafts can learn its tone.
