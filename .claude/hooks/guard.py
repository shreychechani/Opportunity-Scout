#!/usr/bin/env python3
"""PreToolUse hook for Bash: block a few things that must never happen in this repo.

Claude Code sends the tool call as JSON on stdin. Exit code 2 blocks the command and shows
our message to Claude. Patterns are deliberately simple; the permission rules in
settings.json are the main defence, this is the second line.
"""

import json
import re
import sys

RULES = [
    # any mention of a .env file other than .env.example (reading, sourcing, copying, ...)
    (
        r"\.env(?!\.example)(?![\w-])|\.env\.(local|prod|production|dev|development|staging|test)\b",
        "touching .env is not allowed; use environment variables.",
    ),
    (
        r"(^|[;&|]\s*|\s)(env|printenv|set)\s*($|[;&|>])",
        "dumping the environment is not allowed (it contains your keys).",
    ),
    (
        r"(printenv|echo)[^;&|]*\b\$?\{?(ANTHROPIC|TELEGRAM|OPENAI|GITHUB|FIRECRAWL|GMAIL|GROQ)\w*",
        "printing secrets is not allowed.",
    ),
    (
        r"git\s+push\b[^;&|]*(--force\b|--force-with-lease\b|\s-f\b)",
        "force-push is not allowed from Claude Code; do it yourself if you mean it.",
    ),
    (
        r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*\s+(/|~|\.|\./|data)(\s|/|$)",
        "recursive delete of the project, home or data folder is not allowed.",
    ),
    # Still blocked for shell commands. The one allowed sender, the self-only EmailDigest in
    # scout/deliver.py, runs inside `uv run scout run` and needs no exception here; loosening
    # this would only let Claude Code send mail from the shell. Tests guard the code side.
    (
        r"sendmail|smtplib|api\.linkedin\.com|api\.twitter\.com|api\.x\.com",
        "Scout drafts; the user sends. Sending code or calls are not allowed.",
    ),
]


def main() -> int:
    try:
        cmd = json.load(sys.stdin).get("tool_input", {}).get("command", "")
    except (json.JSONDecodeError, AttributeError):
        return 0
    for pattern, message in RULES:
        if re.search(pattern, cmd):
            print(f"Blocked by .claude/hooks/guard.py: {message}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
