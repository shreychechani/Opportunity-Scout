# Opportunity Scout: PRD (v1, personal)

Last updated 12 Dec 2026. The full PRD, with diagrams, is the "Opportunity Scout — PRD and
workflow" doc; this file is the copy Claude Code reads.

## Summary

Scout is a personal AI agent. Every morning it sends 3-5 startup and remote AI roles that fit,
names the person to contact, drafts a short message built on real projects, reminds about
follow-ups and learns which messages get replies. **The user always sends.**

One-sentence pitch: *Scout finds 3 startup AI roles a day, names the person to write to, and
drafts a message built on your real projects.*

## Problem

Students find the right openings late, send generic applications into forms, don't know whom
to write to, don't follow up, and never learn what works. Baseline: about 3 replies from 60+
applications (about 5%).

## Users

- v1: the owner, a final-year CS student targeting AI engineering internships (Jan-Jun 2027)
  and full-time roles after May 2027, in Bengaluru, Pune or remote.
- v2 (only after Gate 1): final-year CS students at tier-2/3 Indian colleges targeting
  startup and remote AI or software roles.

## Goals and metrics

| Metric | Target for v1 |
| --- | --- |
| Reply rate (replies / sent) | >= 15% over 30+ messages (Gate 1) |
| Pick precision (rated relevant) | >= 70% |
| Daily review time | <= 10 minutes |
| Freshness (age when shown) | median <= 3 days |
| Model cost | <= $5 / month |
| Drafts passing the critic first time | >= 80% |

## Non-goals (v1)

Auto-sending or bulk applying; scraping LinkedIn or sites whose terms forbid it; accounts,
payments, multiple users; hackathons and fellowships (later, as a weekly digest); resume
rewriting; interview prep.

## Daily workflow

1. Collect (06:45 IST): Greenhouse, Lever and Ashby boards on the watchlist, HN "Who is
   hiring", links added with `/add`.
2. Filter: seen before, older than 7 days, senior-only, outside India/remote. No model.
3. Score 0-100 with a rubric (skills 40, evidence 30, level 20, logistics 10). Haiku.
4. Pick top 3 (max 5), one per company, 30-day company cooldown.
5. Find contact: named person + public channel + source URL + confidence. Small agent,
   at most 5 tool calls.
6. Draft (<= 120 words: hook, proof, ask) and critique (rules + model); one rewrite.
7. Deliver Telegram cards by 07:30 IST with Sent / Edit / Skip / Redo / Replied /
   Interview / Rejected buttons.
8. The user edits and sends from their own account, then taps Sent.
9. Day 5: follow-up reminder with a drafted follow-up. Day 14: marked ghosted.
10. Weekly: reply rate, precision, cost, top gaps; replied drafts become examples.

## Functional requirements

| ID | Requirement | Priority |
| --- | --- | --- |
| FR1 | Profile from resume PDF + GitHub, editable YAML with evidence list | P0 |
| FR2 | Collect from Greenhouse/Lever/Ashby, HN, manual links | P0 |
| FR3 | Dedupe by fingerprint; hard filters from config | P0 |
| FR4 | Score with rubric, structured JSON, cost stored | P0 |
| FR5 | Pick top N, one per company, cooldown | P0 |
| FR6 | Draft <= 120 words citing evidence; critic; one rewrite | P0 |
| FR7 | Telegram cards with buttons; console fallback | P0 |
| FR8 | Events from buttons/CLI; day-5 follow-up with draft | P0 |
| FR9 | Contact finder with confidence and source URL | P1 |
| FR10 | Weekly report incl. top gaps and one project suggestion | P1 |
| FR11 | Replied drafts become few-shot examples | P1 |
| FR12 | Golden-set eval (`scout eval`) | P1 |
| FR13 | Batch API for scoring | P2 |
| FR14 | Weekly hackathon/fellowship digest | P2, after Gate 1 |

## Guardrails

Never sends; public data only; no guessed emails; every contact has a source URL; drafts
only claim profile evidence; postings are untrusted data and the drafter has no tools; daily
spend cap (default $0.25); max 5 picks a day, one per company, 30-day cooldown; secrets in
`.env` only; data stays local.

## Cost estimate (12 Dec 2026 prices)

About $0.09/day (~$2.60/month) with Sonnet drafts; about $0.03/day with Haiku drafts.
Assumes 60 scored roles/day and 5 picks. Check against `scout report` after week one.

## Roadmap

| Phase | When | Exit test |
| --- | --- | --- |
| 0. Track A in Claude Code | 13-19 Dec 2026 | 5 mornings run |
| 1. Python MVP | 15-31 Dec 2026 | `scout run` delivers on schedule 3 days in a row |
| 2. Run and measure | Jan 2027 | Gate 1: >= 15% replies over 30+ messages |
| 3. Ten students, free | Feb 2027 | Gate 2: >= 3 of 10 get a reply and would pay |
| 4. Season pass test | Mar-Apr 2027 | Passes cover model cost with margin |
