"""SQLite storage. Readings are append-only; every request opens its own short connection."""
import json
import sqlite3
import time
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS readings(
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, kwh REAL, confidence REAL,
  status TEXT NOT NULL,            -- accepted, waiting (needs confirmation) or rejected
  kind TEXT NOT NULL DEFAULT '',   -- first, same, use, topup, drop, fix
  delta REAL NOT NULL DEFAULT 0, crop TEXT, note TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS readings_ts ON readings(ts);
CREATE INDEX IF NOT EXISTS readings_changes ON readings(ts) WHERE status='accepted' AND kind!='same';
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY, ts REAL NOT NULL, kind TEXT NOT NULL, severity TEXT NOT NULL,
  title TEXT NOT NULL, body TEXT NOT NULL, before REAL, after REAL,
  photo_before TEXT, photo_after TEXT, seen INTEGER NOT NULL DEFAULT 0, emailed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS camera(
  ts REAL PRIMARY KEY, ok INTEGER NOT NULL, seconds REAL, temp REAL, battery INTEGER, charging INTEGER,
  rssi INTEGER, memory_kb INTEGER, error TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS sessions(hash TEXT PRIMARY KEY, created REAL NOT NULL, expires REAL NOT NULL, agent TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""

DEFAULTS = {
    "warn_kwh": 200.0, "emergency_kwh": 100.0, "critical_kwh": 50.0,
    "tariff": 0.0,             # rand per kWh; 0 hides money
    "max_kw": 15.0,            # a faster fall than this needs confirming
    "min_confidence": 0.6, "offline_min": 15.0, "hot_c": 45.0, "poll_s": 30.0,
    "daily_report": 1.0, "weekly_report": 1.0, "monthly_report": 1.0, "report_hour": 7.0,
}
LIMITS = {
    "warn_kwh": (0, 100000), "emergency_kwh": (0, 100000), "critical_kwh": (0, 100000), "tariff": (0, 100),
    "max_kw": (1, 100), "min_confidence": (0.3, 0.99), "offline_min": (5, 1440), "hot_c": (35, 60), "poll_s": (20, 900),
    "daily_report": (0, 1), "weekly_report": (0, 1), "monthly_report": (0, 1), "report_hour": (0, 23),
}


class DB:
    def __init__(self, path):
        self.path = str(path)
        with self.open() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    @contextmanager
    def open(self):
        c = sqlite3.connect(self.path, timeout=20)
        c.row_factory = sqlite3.Row
        try:
            with c:
                yield c
        finally:
            c.close()

    def all(self, sql, *a):
        with self.open() as c:
            return [dict(r) for r in c.execute(sql, a)]

    def one(self, sql, *a):
        r = self.all(sql, *a)
        return r[0] if r else None

    def run(self, sql, *a):
        with self.open() as c:
            return c.execute(sql, a).lastrowid

    def get(self, k, default=None):
        r = self.one("SELECT v FROM kv WHERE k=?", k)
        return json.loads(r["v"]) if r else default

    def put(self, k, v):
        self.run("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, json.dumps(v))

    def settings(self):
        return {**DEFAULTS, **self.get("settings", {})}

    def save_settings(self, new):
        """All or nothing. Raises ValueError with a readable message."""
        out = self.settings()
        for k, v in new.items():
            if k not in DEFAULTS:
                raise ValueError(f"unknown setting: {k}")
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ValueError(f"{k} must be a number")
            lo, hi = LIMITS[k]
            if not lo <= v <= hi:
                raise ValueError(f"{k} must be between {lo} and {hi}")
            out[k] = float(v)
        if not out["critical_kwh"] < out["emergency_kwh"] < out["warn_kwh"]:
            raise ValueError("alert levels must go critical < emergency < top up")
        self.put("settings", out)
        return out

    def event(self, kind, severity, title, body, before=None, after=None, photo_before=None, photo_after=None, ts=None):
        return self.run("INSERT INTO events(ts,kind,severity,title,body,before,after,photo_before,photo_after) VALUES(?,?,?,?,?,?,?,?,?)",
                        ts or time.time(), kind, severity, title, body, before, after, photo_before, photo_after)
