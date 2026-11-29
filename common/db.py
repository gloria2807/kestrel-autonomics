"""SQLite persistence: runs, experiments, audit events, policies, training jobs, control flags.

Large artifacts (traces, checkpoints, reports) are files; the DB stores their paths.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from . import paths

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, mode TEXT, created_at REAL, updated_at REAL, finished_at REAL,
  status TEXT, stage TEXT, config_json TEXT, summary_json TEXT, error TEXT, report_path TEXT,
  heartbeat REAL
);
CREATE TABLE IF NOT EXISTS experiments (
  id TEXT PRIMARY KEY, run_id TEXT, idx INTEGER, kind TEXT, status TEXT, policy_version TEXT,
  scenario_json TEXT, scenario_key TEXT, family TEXT, severity REAL, line TEXT, decision TEXT,
  metrics_json TEXT, failure_reason TEXT, trace_path TEXT, error TEXT, attempts INTEGER DEFAULT 0,
  created_at REAL, started_at REAL, finished_at REAL, wall_s REAL
);
CREATE INDEX IF NOT EXISTS exp_run ON experiments(run_id, idx);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, ts REAL, level TEXT, stage TEXT,
  type TEXT, message TEXT, data_json TEXT
);
CREATE INDEX IF NOT EXISTS ev_run ON events(run_id, id);
CREATE TABLE IF NOT EXISTS policies (
  version TEXT PRIMARY KEY, kind TEXT, path TEXT, sha256 TEXT, parent TEXT, run_id TEXT,
  created_at REAL, status TEXT, training_json TEXT, verification_json TEXT
);
CREATE TABLE IF NOT EXISTS training_jobs (
  id TEXT PRIMARY KEY, run_id TEXT, attempt INTEGER, status TEXT, policy_version TEXT,
  config_json TEXT, result_json TEXT, started_at REAL, finished_at REAL
);
CREATE TABLE IF NOT EXISTS control (key TEXT PRIMARY KEY, value TEXT, updated_at REAL);
"""

_lock = threading.RLock()
_conns: dict[str, sqlite3.Connection] = {}


def connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    p = str(db_path or paths.DB_PATH)
    with _lock:
        if p not in _conns:
            Path(p).parent.mkdir(parents=True, exist_ok=True)
            c = sqlite3.connect(p, check_same_thread=False, timeout=30, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)
            _conns[p] = c
        return _conns[p]


def execute(sql: str, args: tuple = ()) -> sqlite3.Cursor:
    with _lock:
        return connect().execute(sql, args)


def query(sql: str, args: tuple = ()) -> list[dict]:
    with _lock:
        return [dict(r) for r in connect().execute(sql, args).fetchall()]


def one(sql: str, args: tuple = ()) -> Optional[dict]:
    rows = query(sql, args)
    return rows[0] if rows else None


def new_id(prefix: str) -> str:
    return f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"


def dumps(o: Any) -> str:
    return json.dumps(o, default=str)


def loads(s: Optional[str]) -> Any:
    return json.loads(s) if s else None


# ---- audit log ------------------------------------------------------------------------
def log_event(run_id: Optional[str], type_: str, message: str, level: str = "info",
              stage: Optional[str] = None, data: Any = None) -> int:
    cur = execute(
        "INSERT INTO events(run_id, ts, level, stage, type, message, data_json) VALUES (?,?,?,?,?,?,?)",
        (run_id, time.time(), level, stage, type_, message, dumps(data) if data is not None else None),
    )
    return int(cur.lastrowid)


def events_since(after_id: int, run_id: Optional[str] = None, limit: int = 500) -> list[dict]:
    if run_id:
        rows = query("SELECT * FROM events WHERE id>? AND run_id=? ORDER BY id LIMIT ?", (after_id, run_id, limit))
    else:
        rows = query("SELECT * FROM events WHERE id>? ORDER BY id LIMIT ?", (after_id, limit))
    for r in rows:
        r["data"] = loads(r.pop("data_json"))
    return rows


# ---- control flags --------------------------------------------------------------------
def set_control(key: str, value: Any) -> None:
    execute("INSERT INTO control(key, value, updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
            (key, dumps(value), time.time()))


def get_control(key: str, default: Any = None) -> Any:
    r = one("SELECT value FROM control WHERE key=?", (key,))
    return loads(r["value"]) if r else default


def reset_connections() -> None:
    """Used by tests that switch KESTREL_DATA_ROOT."""
    with _lock:
        for c in _conns.values():
            c.close()
        _conns.clear()
