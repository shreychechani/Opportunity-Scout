---
description: Track B - take the next unchecked task in docs/TASKS.md and build it test-first
---

1. Read CLAUDE.md and `docs/TASKS.md`. Take the first unchecked task (or the one named in
   $ARGUMENTS).
2. Explain the task in two sentences and list the files you will touch. Ask if anything is
   ambiguous.
3. Use the **test-writer** subagent to write the failing test first. Show it failing.
4. Implement the smallest change that makes it pass. Keep `parse()` pure, route model calls
   through `scout/llm.py`, and follow the rules in CLAUDE.md.
5. Run `uv run pytest -q` and `uv run ruff check .`.
6. Use the **code-reviewer** subagent on the diff and fix what it finds.
7. Tick the task in `docs/TASKS.md` and add a "What I learned" line under it explaining
   the key idea in plain language.
8. Report: what changed, test results, and anything left unverified (for example a live API
   call that needs network).
