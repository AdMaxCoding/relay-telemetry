"""Committed telemetry. PostgreSQL and SQLite share the same schema and queries."""

import os
import sqlite3
import time
from contextlib import contextmanager

from common import DATA, stamp

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings (
    source_id TEXT NOT NULL, run_id TEXT NOT NULL, seq BIGINT NOT NULL,
    metric TEXT NOT NULL, value DOUBLE PRECISION NOT NULL, unit TEXT NOT NULL,
    observed_at TEXT NOT NULL, received_at TEXT NOT NULL,
    PRIMARY KEY(source_id,run_id,seq)
);
CREATE INDEX IF NOT EXISTS history ON readings(source_id,metric,observed_at,run_id,seq);
CREATE INDEX IF NOT EXISTS recent ON readings(observed_at);
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY, source_id TEXT NOT NULL, run_id TEXT NOT NULL,
    rule TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT
);
CREATE INDEX IF NOT EXISTS recent_incident ON incidents(started_at);
CREATE TABLE IF NOT EXISTS totals (
    key_id INTEGER PRIMARY KEY, n BIGINT NOT NULL
);
INSERT INTO totals SELECT 1,(SELECT COUNT(*) FROM readings) WHERE NOT EXISTS
    (SELECT 1 FROM totals WHERE key_id=1) ON CONFLICT(key_id) DO NOTHING;
"""


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, path=DATA / "history.sqlite", url=None):
        self.url = os.getenv("DATABASE_URL") if url is None else url
        self.path = path
        with self.db() as query:
            if not self.url:
                query("PRAGMA journal_mode=WAL")
            for sql in SCHEMA.split(";"):
                if sql.strip():
                    query(sql)

    @contextmanager
    def db(self):
        if self.url:
            import psycopg
            from psycopg.rows import dict_row

            c = psycopg.connect(self.url, row_factory=dict_row, connect_timeout=4)
        else:
            c = sqlite3.connect(self.path, timeout=5)
            c.row_factory = sqlite3.Row
        try:
            with c:
                yield lambda sql, params=(): c.execute(
                    sql.replace("?", "%s") if self.url else sql, params
                )
        finally:
            c.close()

    def write(self, readings, changes):
        received = stamp(round(time.time() * 1000))
        new = []
        with self.db() as q:
            for r in readings:
                key = (r["source_id"], r["run_id"], r["seq"])
                payload = (r["metric"], r["value"], r["unit"], r["observed_at"])
                result = q(
                    """INSERT INTO readings VALUES (?,?,?,?,?,?,?,?)
                    ON CONFLICT (source_id,run_id,seq) DO NOTHING""",
                    (*key, *payload, received),
                )
                if result.rowcount:
                    new.append(r)
                else:
                    old = q(
                        """SELECT metric,value,unit,observed_at FROM readings
                               WHERE source_id=? AND run_id=? AND seq=?""",
                        key,
                    ).fetchone()
                    if any(old[k] != r[k] for k in ("metric", "value", "unit", "observed_at")):
                        raise Conflict("Reading ID already used with another payload")
            for event in changes:
                cols = ("id", "source_id", "run_id", "rule", "started_at", "ended_at")
                r = q(
                    """INSERT INTO incidents VALUES(?,?,?,?,?,?) ON CONFLICT(id)
                         DO UPDATE SET ended_at=COALESCE(incidents.ended_at,excluded.ended_at)
                         WHERE incidents.source_id=excluded.source_id AND incidents.run_id=excluded.run_id
                         AND incidents.rule=excluded.rule AND incidents.started_at=excluded.started_at
                         AND (incidents.ended_at IS NULL OR excluded.ended_at IS NULL
                              OR incidents.ended_at=excluded.ended_at)""",
                    tuple(event[k] for k in cols),
                )
                if not r.rowcount:
                    raise Conflict("Incident ID already used with another payload")
            if new:
                q("UPDATE totals SET n=n+? WHERE key_id=1", (len(new),))
        return new

    def status(self):
        now = round(time.time() * 1000)
        with self.db() as q:
            row = q("SELECT n FROM totals WHERE key_id=1").fetchone()
            rate = q(
                "SELECT COUNT(*) AS n FROM readings WHERE observed_at>=? AND observed_at<=?",
                (stamp(now - 5000), stamp(now)),
            ).fetchone()
            incidents = q("SELECT * FROM incidents ORDER BY started_at DESC LIMIT 200").fetchall()
            return dict(
                total=row["n"],
                rate=round(rate["n"] / 5, 1),
                database="PostgreSQL" if self.url else "SQLite",
                incidents=[dict(r) for r in incidents],
            )

    def history(self, low, high, source=None, metric=None, limit=5000, offset=0):
        filters = ["observed_at>=?", "observed_at<=?"]
        params = [low, high]
        for column, value in [("source_id", source), ("metric", metric)]:
            if value:
                filters.append(f"{column}=?")
                params.append(value)
        with self.db() as q:
            cur = q(
                "SELECT * FROM readings WHERE "
                + " AND ".join(filters)
                + " ORDER BY observed_at,source_id,run_id,seq LIMIT ? OFFSET ?",
                (*params, limit, offset),
            )
            return [dict(row) for row in cur]
