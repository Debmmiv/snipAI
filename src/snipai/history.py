"""Local snip history in SQLite. Stores summaries only; screenshots are never saved."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS snips (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at REAL NOT NULL,
    mode TEXT NOT NULL,
    summary TEXT NOT NULL,
    source_text TEXT
);
CREATE INDEX IF NOT EXISTS idx_snips_created ON snips (created_at DESC);
"""


@dataclass(frozen=True)
class HistoryEntry:
    id: int
    created_at: float
    mode: str
    summary: str
    source_text: str | None


class HistoryStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        # One short-lived connection per call keeps this safe to use from any thread.
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _entry(row: sqlite3.Row) -> HistoryEntry:
        return HistoryEntry(
            row["id"], row["created_at"], row["mode"], row["summary"], row["source_text"]
        )

    def add(
        self,
        mode: str,
        summary: str,
        source_text: str | None = None,
        created_at: float | None = None,
    ) -> int:
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                "INSERT INTO snips (created_at, mode, summary, source_text) VALUES (?, ?, ?, ?)",
                (created_at if created_at is not None else time.time(), mode, summary, source_text),
            )
            return int(cur.lastrowid)

    def list(self, limit: int = 100) -> list[HistoryEntry]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM snips ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._entry(r) for r in rows]

    def get(self, entry_id: int) -> HistoryEntry | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM snips WHERE id = ?", (entry_id,)).fetchone()
        return self._entry(row) if row else None

    def count(self) -> int:
        with closing(self._connect()) as conn:
            return int(conn.execute("SELECT COUNT(*) FROM snips").fetchone()[0])

    def delete(self, entry_id: int) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM snips WHERE id = ?", (entry_id,))

    def clear(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("DELETE FROM snips")

    def prune(self, max_entries: int, max_days: int, now: float | None = None) -> int:
        """Delete entries older than `max_days` and any beyond the newest `max_entries`."""
        cutoff = (now if now is not None else time.time()) - max_days * 86400
        with closing(self._connect()) as conn, conn:
            before = conn.execute("SELECT COUNT(*) FROM snips").fetchone()[0]
            conn.execute("DELETE FROM snips WHERE created_at < ?", (cutoff,))
            conn.execute(
                "DELETE FROM snips WHERE id NOT IN "
                "(SELECT id FROM snips ORDER BY created_at DESC, id DESC LIMIT ?)",
                (max_entries,),
            )
            after = conn.execute("SELECT COUNT(*) FROM snips").fetchone()[0]
        return int(before - after)
