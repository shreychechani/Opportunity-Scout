"""Track A helper: collect and filter roles without any model call, for Claude Code to score.

Usage: uv run python scripts/export_candidates.py [--no-hn]
Writes data/inbox/<date>.json and prints its path.
"""

from __future__ import annotations

import json
import sys

from scout import filters
from scout.config import load_config, root
from scout.pipeline import collect_live
from scout.store import Store, now


def main() -> int:
    cfg = load_config()
    store = Store(cfg.path("db"))
    jobs, errors = collect_live(cfg, include_hn="--no-hn" not in sys.argv)()
    for j in jobs:
        store.add_job(j)
    # Track A scores in Claude Code, not in the database, so remember what was exported
    # already and don't hand the same roles over again tomorrow.
    pending = [
        j
        for j in store.unscored_jobs(cfg.filters.max_age_days)
        if not store.get(f"exported:{j.fingerprint}")
    ]
    kept, dropped = filters.apply(pending, cfg.filters)
    out_dir = root() / "data" / "inbox"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{now().date().isoformat()}.json"
    rows = [
        {"fingerprint": j.fingerprint, **j.model_dump(mode="json")}
        for j in kept[: cfg.max_scored_per_run]
    ]
    out.write_text(json.dumps(rows, indent=1))
    for r in rows:
        store.set(f"exported:{r['fingerprint']}", now().date().isoformat())
    print(f"{len(jobs)} fetched, {len(kept)} candidates, {len(dropped)} filtered out")
    for e in errors:
        print(f"error: {e}")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
