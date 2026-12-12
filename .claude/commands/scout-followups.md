---
description: Track A - draft follow-ups for messages sent 5+ days ago with no reply, and mark 14-day silences as ghosted
---

Read `data/tracker.csv` and `data/profile.yaml`.

1. For every row with status `sent`, a `sent_on` date 5 or more days ago and no outcome,
   draft a follow-up of at most 60 words that adds one new useful thing (a demo link, a
   one-line idea about their product, an update). Use the outreach-writing skill's
   follow-up rules. Show each draft with the company, the contact and the original date.
2. For rows sent 14 or more days ago with no outcome, set outcome to `ghosted`.
3. Save the tracker. Never send anything; the user sends.
