"""SQLite storage. One file, plain SQL, no ORM, so every query is easy to read and change."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from scout.models import Contact, Draft, Job, Score

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  fingerprint TEXT PRIMARY KEY,
  source TEXT, company TEXT, title TEXT, location TEXT, remote INTEGER,
  url TEXT, posted_at TEXT, description TEXT, first_seen TEXT
);
CREATE TABLE IF NOT EXISTS scores (
  id INTEGER PRIMARY KEY, job_fp TEXT, fit INTEGER, why_fit TEXT, missing TEXT,
  evidence_ids TEXT, level_ok INTEGER, model TEXT, cost_usd REAL, created_at TEXT
);
CREATE TABLE IF NOT EXISTS picks (
  id INTEGER PRIMARY KEY, job_fp TEXT, run_date TEXT, rank INTEGER, user_rating TEXT
);
CREATE TABLE IF NOT EXISTS contacts (
  pick_id INTEGER PRIMARY KEY, name TEXT, role TEXT, channel TEXT, url TEXT,
  confidence TEXT, source_url TEXT
);
CREATE TABLE IF NOT EXISTS drafts (
  id INTEGER PRIMARY KEY, pick_id INTEGER, kind TEXT, text TEXT, cited TEXT,
  company_fact TEXT, critic_passed INTEGER, critic_notes TEXT, model TEXT,
  cost_usd REAL, edited INTEGER DEFAULT 0, created_at TEXT, style TEXT
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY, pick_id INTEGER, type TEXT, at TEXT
);
CREATE TABLE IF NOT EXISTS examples (
  draft_id INTEGER PRIMARY KEY, reason TEXT, active INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS deliveries (
  chat_id TEXT, message_id INTEGER, pick_id INTEGER, kind TEXT DEFAULT 'first',
  PRIMARY KEY (chat_id, message_id)
);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY, started_at TEXT, jobs_seen INTEGER, new_jobs INTEGER,
  candidates INTEGER, picks INTEGER, tokens_in INTEGER, tokens_out INTEGER,
  cost_usd REAL, errors TEXT
);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""


def now() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


class Store:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        """Add columns that newer versions need to a database made by an older version."""
        cols = {r[1] for r in self.db.execute("PRAGMA table_info(drafts)")}
        if "style" not in cols:
            self.db.execute("ALTER TABLE drafts ADD COLUMN style TEXT")
            self.db.commit()

    # ---- jobs -------------------------------------------------------------
    def add_job(self, job: Job) -> bool:
        """Insert a job; return False if its fingerprint was already stored."""
        cur = self.db.execute(
            "INSERT OR IGNORE INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                job.fingerprint,
                job.source,
                job.company,
                job.title,
                job.location,
                int(job.remote),
                job.url,
                iso(job.posted_at),
                job.description,
                iso(now()),
            ),
        )
        self.db.commit()
        return cur.rowcount == 1

    def get_job(self, fp: str) -> Job:
        r = self.db.execute("SELECT * FROM jobs WHERE fingerprint=?", (fp,)).fetchone()
        if r is None:
            raise KeyError(fp)
        return Job(
            source=r["source"],
            company=r["company"],
            title=r["title"],
            location=r["location"],
            remote=bool(r["remote"]),
            url=r["url"],
            posted_at=datetime.fromisoformat(r["posted_at"]) if r["posted_at"] else None,
            description=r["description"],
        )

    def unscored_jobs(self, days: int = 7) -> list[Job]:
        """Jobs stored recently that have never been scored (new, manual, or left over
        from a run that hit its budget)."""
        since = iso(now() - timedelta(days=days))
        rows = self.db.execute(
            "SELECT fingerprint FROM jobs WHERE first_seen >= ? AND fingerprint NOT IN"
            " (SELECT job_fp FROM scores) ORDER BY first_seen",
            (since,),
        ).fetchall()
        return [self.get_job(r[0]) for r in rows]

    # ---- scores and picks ---------------------------------------------------
    def save_score(self, fp: str, s: Score, model: str, cost: float) -> None:
        self.db.execute(
            "INSERT INTO scores (job_fp, fit, why_fit, missing, evidence_ids, level_ok, model,"
            " cost_usd, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                fp,
                s.fit,
                s.why_fit,
                json.dumps(s.missing),
                json.dumps(s.evidence_ids),
                int(s.level_ok),
                model,
                cost,
                iso(now()),
            ),
        )
        self.db.commit()

    def latest_score(self, fp: str) -> Score | None:
        r = self.db.execute(
            "SELECT * FROM scores WHERE job_fp=? ORDER BY id DESC LIMIT 1", (fp,)
        ).fetchone()
        if r is None:
            return None
        return Score(
            fit=r["fit"],
            why_fit=r["why_fit"],
            missing=json.loads(r["missing"]),
            evidence_ids=json.loads(r["evidence_ids"]),
            level_ok=bool(r["level_ok"]),
        )

    def add_pick(self, fp: str, rank: int) -> int:
        cur = self.db.execute(
            "INSERT INTO picks (job_fp, run_date, rank) VALUES (?,?,?)",
            (fp, now().date().isoformat(), rank),
        )
        self.db.commit()
        return int(cur.lastrowid)

    def has_pick(self, pick_id: int) -> bool:
        return self.db.execute("SELECT 1 FROM picks WHERE id=?", (pick_id,)).fetchone() is not None

    def delete_pick(self, pick_id: int) -> None:
        """Undo a pick whose card could not be built, so it doesn't count for the cooldown."""
        for table, col in (
            ("picks", "id"),
            ("contacts", "pick_id"),
            ("drafts", "pick_id"),
            ("events", "pick_id"),
        ):
            self.db.execute(f"DELETE FROM {table} WHERE {col}=?", (pick_id,))
        self.db.commit()

    def scored_unpicked(self, days: int) -> list[tuple[Job, Score]]:
        """Latest score of every role first seen in the last `days` days and never picked."""
        since = iso(now() - timedelta(days=days))
        rows = self.db.execute(
            "SELECT j.fingerprint FROM jobs j WHERE j.first_seen >= ?"
            " AND j.fingerprint IN (SELECT job_fp FROM scores)"
            " AND j.fingerprint NOT IN (SELECT job_fp FROM picks)",
            (since,),
        ).fetchall()
        out = []
        for r in rows:
            s = self.latest_score(r[0])
            if s is not None:
                out.append((self.get_job(r[0]), s))
        return out

    def pick_job(self, pick_id: int) -> Job:
        r = self.db.execute("SELECT job_fp FROM picks WHERE id=?", (pick_id,)).fetchone()
        if r is None:
            raise KeyError(f"no pick {pick_id}")
        return self.get_job(r["job_fp"])

    def pick_fp(self, pick_id: int) -> str:
        r = self.db.execute("SELECT job_fp FROM picks WHERE id=?", (pick_id,)).fetchone()
        if r is None:
            raise KeyError(f"no pick {pick_id}")
        return r[0]

    def rate_pick(self, pick_id: int, rating: str) -> None:
        self.db.execute("UPDATE picks SET user_rating=? WHERE id=?", (rating, pick_id))
        self.db.commit()

    def companies_picked_since(self, days: int) -> set[str]:
        since = (now() - timedelta(days=days)).date().isoformat()
        rows = self.db.execute(
            "SELECT DISTINCT lower(j.company) FROM picks p JOIN jobs j ON j.fingerprint=p.job_fp"
            " WHERE p.run_date >= ?",
            (since,),
        ).fetchall()
        return {r[0] for r in rows}

    # ---- contacts and drafts ---------------------------------------------
    def save_contact(self, pick_id: int, c: Contact) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO contacts VALUES (?,?,?,?,?,?,?)",
            (pick_id, c.name, c.role, c.channel, c.url, c.confidence, c.source_url),
        )
        self.db.commit()

    def get_contact(self, pick_id: int) -> Contact | None:
        r = self.db.execute("SELECT * FROM contacts WHERE pick_id=?", (pick_id,)).fetchone()
        if r is None:
            return None
        return Contact(
            name=r["name"],
            role=r["role"],
            channel=r["channel"],
            url=r["url"],
            confidence=r["confidence"],
            source_url=r["source_url"],
        )

    def save_draft(
        self,
        pick_id: int,
        kind: str,
        d: Draft,
        passed: bool,
        notes: list[str],
        model: str,
        cost: float,
        edited: bool = False,
    ) -> int:
        cur = self.db.execute(
            "INSERT INTO drafts (pick_id, kind, text, cited, company_fact, critic_passed,"
            " critic_notes, model, cost_usd, edited, created_at, style)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                pick_id,
                kind,
                d.message,
                json.dumps(d.cited_evidence_ids),
                d.company_fact,
                int(passed),
                json.dumps(notes),
                model,
                cost,
                int(edited),
                iso(now()),
                d.style,
            ),
        )
        self.db.commit()
        return int(cur.lastrowid)

    # Each pick's ask style is the style of its latest first-message draft.
    _PICK_STYLE = (
        "SELECT pick_id, style FROM drafts WHERE kind='first' AND style <> ''"
        " AND id IN (SELECT MAX(id) FROM drafts WHERE kind='first' GROUP BY pick_id)"
    )

    def style_counts(self) -> dict[str, int]:
        """How many picks got each ask style so far (used to keep the two groups even)."""
        rows = self.db.execute(f"SELECT style, COUNT(*) FROM ({self._PICK_STYLE}) GROUP BY style")
        return {r[0]: r[1] for r in rows}

    def style_results(self) -> dict[str, tuple[int, int]]:
        """All-time {style: (picks sent, picks that got a reply or interview)}."""
        rows = self.db.execute(
            f"SELECT d.style,"
            " COUNT(DISTINCT CASE WHEN e.type='sent' THEN d.pick_id END),"
            " COUNT(DISTINCT CASE WHEN e.type IN ('replied','interview') THEN d.pick_id END)"
            f" FROM ({self._PICK_STYLE}) d JOIN events e ON e.pick_id = d.pick_id GROUP BY d.style"
        )
        return {r[0]: (r[1], r[2]) for r in rows}

    def latest_draft(self, pick_id: int, kind: str = "first") -> sqlite3.Row | None:
        return self.db.execute(
            "SELECT * FROM drafts WHERE pick_id=? AND kind=? ORDER BY id DESC LIMIT 1",
            (pick_id, kind),
        ).fetchone()

    def example_messages(self, limit: int = 3) -> list[str]:
        rows = self.db.execute(
            "SELECT d.text FROM examples e JOIN drafts d ON d.id=e.draft_id WHERE e.active=1"
            " ORDER BY e.draft_id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [r[0] for r in rows]

    def promote_example(self, draft_id: int, reason: str) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO examples (draft_id, reason) VALUES (?,?)", (draft_id, reason)
        )
        self.db.commit()

    # ---- events -----------------------------------------------------------
    def add_event(self, pick_id: int, type_: str, at: datetime | None = None) -> None:
        self.db.execute(
            "INSERT INTO events (pick_id, type, at) VALUES (?,?,?)",
            (pick_id, type_, iso(at or now())),
        )
        self.db.commit()

    def events(self, pick_id: int) -> list[tuple[str, datetime]]:
        rows = self.db.execute(
            "SELECT type, at FROM events WHERE pick_id=? ORDER BY at", (pick_id,)
        ).fetchall()
        return [(r[0], datetime.fromisoformat(r[1])) for r in rows]

    def sent_pick_ids(self) -> list[int]:
        rows = self.db.execute(
            "SELECT DISTINCT e.pick_id FROM events e JOIN picks p ON p.id = e.pick_id"
            " WHERE e.type='sent'"
        ).fetchall()
        return [r[0] for r in rows]

    # ---- telegram message map, runs, key-value -------------------------------
    def save_delivery(self, chat_id: str, message_id: int, pick_id: int, kind: str = "first"):
        self.db.execute(
            "INSERT OR REPLACE INTO deliveries VALUES (?,?,?,?)",
            (str(chat_id), message_id, pick_id, kind),
        )
        self.db.commit()

    def pick_for_message(self, chat_id: str, message_id: int) -> tuple[int, str] | None:
        r = self.db.execute(
            "SELECT pick_id, kind FROM deliveries WHERE chat_id=? AND message_id=?",
            (str(chat_id), message_id),
        ).fetchone()
        return (r[0], r[1]) if r else None

    def log_run(self, **f: object) -> None:
        cols = [
            "started_at",
            "jobs_seen",
            "new_jobs",
            "candidates",
            "picks",
            "tokens_in",
            "tokens_out",
            "cost_usd",
            "errors",
        ]
        self.db.execute(
            f"INSERT INTO runs ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
            [f.get(c) for c in cols],
        )
        self.db.commit()

    def get(self, k: str, default: str = "") -> str:
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return r[0] if r else default

    def set(self, k: str, v: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, v))
        self.db.commit()

    def query(self, sql: str, params: Iterable[object] = ()) -> list[sqlite3.Row]:
        return self.db.execute(sql, tuple(params)).fetchall()
