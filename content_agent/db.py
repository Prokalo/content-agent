"""SQLite storage for daily batches and their posts.

A batch is one morning's run. Each batch holds one post per platform. A post
moves through: draft -> approved -> published (or skipped / failed).
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    story_title TEXT NOT NULL,
    story_url TEXT NOT NULL,
    story_source TEXT NOT NULL,
    angle TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES batches(id),
    platform TEXT NOT NULL,
    body TEXT NOT NULL,
    extra TEXT NOT NULL DEFAULT '{}',
    image_path TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    publish_at TEXT,
    published_at TEXT,
    remote_id TEXT,
    error TEXT,
    UNIQUE(batch_id, platform)
);
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS seen_stories (
    url TEXT PRIMARY KEY,
    first_seen TEXT NOT NULL
);
"""

STATUSES = {"draft", "approved", "publishing", "published", "skipped", "failed"}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self._conn
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    # --- stories -----------------------------------------------------------
    def seen(self, url: str) -> bool:
        row = self._conn.execute("SELECT 1 FROM seen_stories WHERE url = ?", (url,)).fetchone()
        return row is not None

    def mark_seen(self, url: str) -> None:
        with self.tx() as c:
            c.execute("INSERT OR IGNORE INTO seen_stories(url, first_seen) VALUES (?, ?)", (url, utcnow()))

    # --- key/value (refreshed tokens) --------------------------------------
    def get_kv(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_kv(self, key: str, value: str) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO kv(key, value, updated_at) VALUES (?, ?, ?) "
                      "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                      (key, value, utcnow()))

    # --- batches -----------------------------------------------------------
    def create_batch(self, story_title: str, story_url: str, story_source: str, angle: str = "") -> int:
        with self.tx() as c:
            cur = c.execute(
                "INSERT INTO batches(created_at, story_title, story_url, story_source, angle) VALUES (?, ?, ?, ?, ?)",
                (utcnow(), story_title, story_url, story_source, angle),
            )
            return int(cur.lastrowid)

    def next_issue_number(self) -> int:
        """The number printed on the next picture card (N.001, N.002, ...)."""
        row = self._conn.execute("SELECT COALESCE(MAX(id), 0) FROM batches").fetchone()
        return row[0] + 1

    def latest_batch(self) -> sqlite3.Row | None:
        return self._conn.execute("SELECT * FROM batches ORDER BY id DESC LIMIT 1").fetchone()

    def get_batch(self, batch_id: int) -> sqlite3.Row | None:
        return self._conn.execute("SELECT * FROM batches WHERE id = ?", (batch_id,)).fetchone()

    def recent_batches(self, limit: int = 14) -> list[sqlite3.Row]:
        return list(self._conn.execute("SELECT * FROM batches ORDER BY id DESC LIMIT ?", (limit,)))

    # --- posts -------------------------------------------------------------
    def add_post(self, batch_id: int, platform: str, body: str, extra: dict | None = None,
                 image_path: str | None = None) -> int:
        with self.tx() as c:
            cur = c.execute(
                "INSERT INTO posts(batch_id, platform, body, extra, image_path) VALUES (?, ?, ?, ?, ?)",
                (batch_id, platform, body, json.dumps(extra or {}), image_path),
            )
            return int(cur.lastrowid)

    def posts_for_batch(self, batch_id: int) -> list[sqlite3.Row]:
        return list(self._conn.execute("SELECT * FROM posts WHERE batch_id = ? ORDER BY id", (batch_id,)))

    def get_post(self, post_id: int) -> sqlite3.Row | None:
        return self._conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()

    def update_extra(self, post_id: int, **values) -> None:
        post = self.get_post(post_id)
        if post is None:
            return
        extra = json.loads(post["extra"] or "{}")
        extra.update(values)
        with self.tx() as c:
            c.execute("UPDATE posts SET extra = ? WHERE id = ? AND status = 'draft'", (json.dumps(extra), post_id))

    def update_body(self, post_id: int, body: str) -> None:
        with self.tx() as c:
            c.execute("UPDATE posts SET body = ? WHERE id = ? AND status = 'draft'", (body, post_id))

    def set_status(self, post_id: int, status: str, **fields: str | None) -> None:
        if status not in STATUSES:
            raise ValueError(f"unknown status {status!r}")
        allowed = {"publish_at", "published_at", "remote_id", "error"}
        sets, values = ["status = ?"], [status]
        for key, value in fields.items():
            if key not in allowed:
                raise ValueError(f"unknown field {key!r}")
            sets.append(f"{key} = ?")
            values.append(value)
        values.append(post_id)
        with self.tx() as c:
            c.execute(f"UPDATE posts SET {', '.join(sets)} WHERE id = ?", values)

    def claim_for_publishing(self, post_id: int) -> bool:
        """Atomically move approved -> publishing so a post is never sent twice."""
        with self.tx() as c:
            cur = c.execute("UPDATE posts SET status = 'publishing' WHERE id = ? AND status = 'approved'", (post_id,))
            return cur.rowcount == 1

    def due_posts(self, now_iso: str) -> list[sqlite3.Row]:
        return list(self._conn.execute(
            "SELECT * FROM posts WHERE status = 'approved' AND publish_at IS NOT NULL AND publish_at <= ? ORDER BY id",
            (now_iso,),
        ))
