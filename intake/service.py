"""Incident records: parse once, store, de-duplicate, queue for the Sentinel."""
from __future__ import annotations

import time
from typing import Optional

from common import db

from .parser import parse_incident

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
  id TEXT PRIMARY KEY, received_at REAL, source TEXT, filename TEXT, status TEXT,
  result_json TEXT, run_id TEXT, updated_at REAL
);
"""
MAX_BYTES = 200_000


def _ensure():
    db.connect().executescript(SCHEMA)


def submit_incident(raw: bytes | str, source: str, filename: Optional[str] = None, mode: Optional[str] = None,
                    queue: bool = True) -> dict:
    """Parse an untrusted report and (if it names a testable condition) queue it for an autonomous run."""
    _ensure()
    if isinstance(raw, (bytes, str)) and len(raw) > MAX_BYTES:
        raw = raw[:MAX_BYTES]
    res = parse_incident(raw, mode)
    d = res.to_dict()
    existing = db.one("SELECT * FROM incidents WHERE id=?", (res.incident_id,))
    if existing:
        db.log_event(None, "incident_duplicate", f"Incident {res.incident_id} already received; not re-queued",
                     "warning", data={"source": source, "filename": filename})
        return {**d, "status": "duplicate", "run_id": existing["run_id"]}
    status = ("queued" if queue else "parsed") if res.actionable else "no_testable_condition"
    db.execute("INSERT INTO incidents(id, received_at, source, filename, status, result_json, updated_at) "
               "VALUES (?,?,?,?,?,?,?)", (res.incident_id, time.time(), source, filename, status, db.dumps(d),
                                          time.time()))
    db.log_event(None, "incident_received",
                 f"Incident {res.incident_id} from {source}: {len(res.hypotheses)} testable condition(s), "
                 f"{len(res.injections)} embedded instruction(s) ignored, {len(res.rejected)} value(s) rejected"
                 f" -> {status}", "warning" if res.injections else "info",
                 data={"incident_id": res.incident_id, "filename": filename, "status": status,
                       "focus": d["focus"], "injections": res.injections, "rejected": res.rejected,
                       "conflicts": res.conflicts, "warnings": res.warnings, "mode": res.mode})
    return {**d, "status": status}


def next_queued() -> Optional[dict]:
    _ensure()
    r = db.one("SELECT * FROM incidents WHERE status='queued' ORDER BY received_at LIMIT 1")
    if r:
        r["result"] = db.loads(r.pop("result_json"))
    return r


def mark(incident_id: str, status: str, run_id: Optional[str] = None) -> None:
    _ensure()
    db.execute("UPDATE incidents SET status=?, run_id=COALESCE(?, run_id), updated_at=? WHERE id=?",
               (status, run_id, time.time(), incident_id))


def get(incident_id: str) -> Optional[dict]:
    _ensure()
    r = db.one("SELECT * FROM incidents WHERE id=?", (incident_id,))
    if r:
        r["result"] = db.loads(r.pop("result_json"))
    return r


def list_incidents(limit: int = 50) -> list[dict]:
    _ensure()
    rows = db.query("SELECT * FROM incidents ORDER BY received_at DESC LIMIT ?", (limit,))
    for r in rows:
        r["result"] = db.loads(r.pop("result_json"))
    return rows
