"""Fila de comentários em SQLite."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS comments (
    id TEXT PRIMARY KEY,
    media_id TEXT, post_caption TEXT, username TEXT, text TEXT, ts TEXT,
    category TEXT, reason TEXT, draft TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    note TEXT, sent_at REAL, created_at REAL NOT NULL
)"""

# new -> skipped | queued | auto | deferred
# queued -> approved (humano) | skipped
# auto / approved -> sent | dry_run | failed
_COLUMNS = {"category", "reason", "draft", "status", "note", "sent_at"}


class Store:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.execute(SCHEMA)
        self.db.commit()

    def add_new(self, row: dict) -> bool:
        cur = self.db.execute(
            "INSERT OR IGNORE INTO comments (id, media_id, post_caption, username, text, ts, created_at)"
            " VALUES (:id, :media_id, :post_caption, :username, :text, :ts, :created_at)",
            {**row, "created_at": time.time()},
        )
        self.db.commit()
        return cur.rowcount == 1

    def by_status(self, *statuses: str) -> list[sqlite3.Row]:
        marks = ",".join("?" * len(statuses))
        return self.db.execute(
            f"SELECT * FROM comments WHERE status IN ({marks}) ORDER BY created_at, id", statuses
        ).fetchall()

    def update(self, comment_id: str, **fields) -> None:
        bad = set(fields) - _COLUMNS
        if bad:
            raise ValueError(f"colunas inválidas: {bad}")
        sets = ", ".join(f"{k} = ?" for k in fields)
        self.db.execute(f"UPDATE comments SET {sets} WHERE id = ?", (*fields.values(), comment_id))
        self.db.commit()

    def sent_since(self, since_ts: float) -> int:
        return self.db.execute(
            "SELECT COUNT(*) FROM comments WHERE status = 'sent' AND sent_at >= ?", (since_ts,)
        ).fetchone()[0]

    def counts(self) -> dict[str, int]:
        rows = self.db.execute("SELECT status, COUNT(*) n FROM comments GROUP BY status").fetchall()
        return {r["status"]: r["n"] for r in rows}
