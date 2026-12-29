"""A durable FIFO and local controls. The agent can keep collecting with the API down."""

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from uuid import uuid4

from common import DATA

MAX_PENDING = int(os.getenv("RELAY_MAX_PENDING", "200000"))
MAX_TICKS = 6000
DEFAULTS = {"profile": "city", "loss": False, "heat": False, "pause": False, "record": None}


class Local:
    def __init__(self, path=DATA / "edge.sqlite"):
        self.path = path
        with self.db() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript("""
                CREATE TABLE IF NOT EXISTS state (k TEXT PRIMARY KEY, v TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS pending (id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS rejected (id INTEGER PRIMARY KEY, payload TEXT NOT NULL, reason TEXT);
                CREATE TABLE IF NOT EXISTS captures (id TEXT PRIMARY KEY, created INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS ticks (capture TEXT, ms INTEGER, frames TEXT, PRIMARY KEY(capture,ms));
            """)

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=5)
        try:
            with c:
                yield c
        finally:
            c.close()

    @staticmethod
    def _get(c, key, default=None):
        row = c.execute("SELECT v FROM state WHERE k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    @staticmethod
    def _put(c, key, value):
        c.execute("INSERT OR REPLACE INTO state VALUES (?,?)", (key, json.dumps(value)))

    def settings(self):
        with self.db() as c:
            return {**DEFAULTS, **self._get(c, "controls", {})}

    def control(self, values):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            ctl = {**DEFAULTS, **self._get(c, "controls", {}), **values}
            self._put(c, "controls", ctl)
            return ctl

    def recording(self, start):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            ctl = {**DEFAULTS, **self._get(c, "controls", {})}
            key = ctl["record"]
            if start and not key:
                key = uuid4().hex
                c.execute("INSERT INTO captures VALUES (?,?)", (key, int(time.time() * 1000)))
            ctl["record"] = key if start else None
            self._put(c, "controls", ctl)
            return key

    def captures(self):
        with self.db() as c:
            return [
                dict(id=k, created=t, ticks=n, duration=d or 0)
                for k, t, n, d in c.execute(
                    """SELECT a.id,a.created,COUNT(b.ms),MAX(b.ms) FROM captures a
                   LEFT JOIN ticks b ON a.id=b.capture GROUP BY a.id ORDER BY a.created DESC"""
                )
            ]

    def trace(self, key):
        with self.db() as c:
            return [
                (t, json.loads(raw))
                for t, raw in c.execute(
                    "SELECT ms,frames FROM ticks WHERE capture=? ORDER BY ms", (key,)
                )
            ]

    def capture(self, key, elapsed, frames):
        if elapsed >= MAX_TICKS * 100:
            self.recording(False)
            return
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            if self._get(c, "controls", {}).get("record") == key:
                c.execute(
                    "INSERT OR IGNORE INTO ticks VALUES (?,?,?)", (key, elapsed, json.dumps(frames))
                )

    def enqueue(self, rows, stats):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            count = c.execute("SELECT COUNT(*) FROM pending").fetchone()[0]
            keep = min(len(rows), max(0, MAX_PENDING - count))
            c.executemany(
                "INSERT INTO pending(payload) VALUES (?)", [(json.dumps(r),) for r in rows[:keep]]
            )
            if len(rows) > keep:
                self._put(c, "dropped", self._get(c, "dropped", 0) + len(rows) - keep)
            self._put(c, "stats", {**stats, "updated": round(time.time() * 1000)})

    def pending(self, size=50):
        with self.db() as c:
            return [
                (i, json.loads(r))
                for i, r in c.execute("SELECT id,payload FROM pending ORDER BY id LIMIT ?", (size,))
            ]

    def finish(self, through_id, reason=None):
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            if reason is not None:
                c.execute(
                    "INSERT INTO rejected SELECT id,payload,? FROM pending WHERE id<=?",
                    (reason, through_id),
                )
            c.execute("DELETE FROM pending WHERE id<=?", (through_id,))

    def status(self):
        with self.db() as c:
            ctl = {**DEFAULTS, **self._get(c, "controls", {})}
            return dict(
                controls=ctl,
                **self._get(c, "stats", {}),
                queued=c.execute("SELECT COUNT(*) FROM pending").fetchone()[0],
                dropped=self._get(c, "dropped", 0),
                quarantined=c.execute("SELECT COUNT(*) FROM rejected").fetchone()[0],
            )
