"""Small helpers shared by the source adapters."""

from __future__ import annotations

import html
import re


def html_to_text(s: str) -> str:
    """Good-enough HTML to text for job descriptions (no extra dependency)."""
    s = html.unescape(s or "")
    # keep absolute link targets ("Jane (https://x.com/jane)") so profile links survive
    s = re.sub(r'(?is)<a\s[^>]*href=["\'](https?://[^"\']+)["\'][^>]*>(.*?)</a>', r"\2 (\1)", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"[ \t]+", " ", s)
    lines = (ln.strip() for ln in s.splitlines())
    return "\n".join(ln for ln in lines if ln)
