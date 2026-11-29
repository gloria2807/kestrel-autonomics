"""Sentinel: the always-on autonomous loop. No button, no command, no human.

Once the backend (or `python kestrel.py sentinel`) is running, the Sentinel by itself:
  1. watches inbox/incidents/ for field reports (email, text, transcripts) and parses them,
  2. starts an Autopilot run that first reproduces each reported condition,
  3. when idle, starts scheduled hardening cycles (new seed each cycle = new exploration),
and stops itself at its limits: one run at a time, a daily cycle cap, a cooldown between runs,
and the kill switch, which pauses everything until a human resets it.
"""
from __future__ import annotations

import os
import shutil
import threading
import time
from pathlib import Path
from typing import Optional

from common import db, paths
from common.profiles import profile_config
from common.safety import RunConfig, kill_engaged, safe_path

ALLOWED_SUFFIXES = {".txt", ".md", ".eml", ".json", ".log", ".transcript"}
SCHEDULED_LIKE = '%"trigger":"schedule"%'  # RunConfig JSON as stored by Orchestrator (compact separators)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


class Sentinel:
    def __init__(self, manager, interval_min: Optional[int] = None, max_cycles_per_day: Optional[int] = None,
                 cooldown_s: Optional[int] = None, schedule_profile: Optional[str] = None,
                 incident_profile: Optional[str] = None, tick_s: float = 2.0):
        self.manager = manager
        self.interval_s = 60 * (interval_min if interval_min is not None else _env_int("KESTREL_SENTINEL_INTERVAL_MIN", 360))
        self.max_cycles = max_cycles_per_day if max_cycles_per_day is not None else _env_int("KESTREL_SENTINEL_MAX_CYCLES_PER_DAY", 4)
        self.cooldown_s = cooldown_s if cooldown_s is not None else _env_int("KESTREL_SENTINEL_COOLDOWN_S", 60)
        self.schedule_profile = schedule_profile or os.environ.get("KESTREL_SENTINEL_PROFILE", "default")
        self.incident_profile = incident_profile or os.environ.get("KESTREL_INCIDENT_PROFILE", "demo")
        self.tick_s = tick_s
        self.first_delay_s = _env_int("KESTREL_SENTINEL_FIRST_DELAY_S", 45)
        self.started_at = time.time()
        self.stop = threading.Event()
        self.thread: Optional[threading.Thread] = None
        self.state = "stopped"
        self.last_action = ""
        self.last_start = 0.0
        self._kill_logged = False

    # ---- lifecycle ---------------------------------------------------------------------------
    def start(self) -> None:
        paths.ensure_dirs()
        if self.thread and self.thread.is_alive():
            return
        self.stop.clear()
        self.started_at = time.time()
        self.thread = threading.Thread(target=self._loop, name="kestrel-sentinel", daemon=True)
        self.thread.start()
        db.log_event(None, "sentinel_started",
                     f"Sentinel online: watching {paths.INCIDENT_INBOX}, hardening cycle every "
                     f"{self.interval_s // 60} min (max {self.max_cycles}/day)",
                     data=self.status())

    def shutdown(self) -> None:
        self.stop.set()

    def status(self) -> dict:
        return {"state": self.state, "last_action": self.last_action, "interval_min": self.interval_s // 60,
                "max_cycles_per_day": self.max_cycles, "cycles_last_24h": self._cycles_last_24h(),
                "cooldown_s": self.cooldown_s, "schedule_profile": self.schedule_profile,
                "incident_profile": self.incident_profile, "next_cycle_in_s": self._next_cycle_in(),
                "inbox": str(paths.INCIDENT_INBOX)}

    # ---- decisions -----------------------------------------------------------------------------
    def _cycles_last_24h(self) -> int:
        r = db.one("SELECT COUNT(*) n FROM runs WHERE config_json LIKE ? AND created_at > ?",
                   (SCHEDULED_LIKE, time.time() - 86400))
        return int(r["n"]) if r else 0

    def _last_scheduled(self) -> float:
        r = db.one("SELECT MAX(created_at) m FROM runs WHERE config_json LIKE ?", (SCHEDULED_LIKE,))
        return float(r["m"] or 0.0) if r else 0.0

    def _next_cycle_in(self) -> int:
        due = max(self._last_scheduled() + self.interval_s, self.started_at + self.first_delay_s)
        return max(0, int(due - time.time()))

    def _decide(self, action: str, message: str, data=None) -> None:
        self.last_action = message
        db.log_event(None, "sentinel_decision", message, data={"action": action, **(data or {})})

    def _loop(self) -> None:
        self.state = "watching"
        while not self.stop.is_set():
            try:
                self.tick()
            except Exception as e:  # the Sentinel must never die silently
                db.log_event(None, "sentinel_error", f"Sentinel tick failed: {type(e).__name__}: {e}", "error")
            self.stop.wait(self.tick_s)
        self.state = "stopped"

    def tick(self) -> Optional[str]:
        """One decision step. Returns the run id it started, if any."""
        from intake import service

        if kill_engaged():
            self.state = "paused (kill switch)"
            if not self._kill_logged:
                self._decide("pause", "Kill switch engaged: Sentinel paused; no new runs until a human resets it")
                self._kill_logged = True
            return None
        self._kill_logged = False
        self._ingest_inbox(service)
        if self.manager.active():
            self.state = f"supervising run {self.manager.active()}"
            return None
        other = getattr(self.manager, "live_elsewhere", lambda: None)()
        if other:
            self.state = f"waiting: run {other} active in another process"
            return None
        if time.time() - self.last_start < self.cooldown_s:
            self.state = "cooldown"
            return None
        inc = service.next_queued()
        if inc:
            return self._start_incident_run(inc, service)
        if self._next_cycle_in() == 0:
            if self._cycles_last_24h() >= self.max_cycles:
                self.state = "daily cycle cap reached"
                return None
            return self._start_scheduled_run()
        self.state = "watching"
        return None

    def _ingest_inbox(self, service) -> None:
        inbox = paths.INCIDENT_INBOX
        inbox.mkdir(parents=True, exist_ok=True)
        for f in sorted(inbox.iterdir()):
            if not f.is_file():
                continue
            if time.time() - f.stat().st_mtime < 1.0:
                continue  # still being written
            dest = safe_path(paths.PROCESSED_DIR / f"{int(time.time())}_{f.name}")
            if f.suffix.lower() not in ALLOWED_SUFFIXES or f.stat().st_size > service.MAX_BYTES:
                shutil.move(str(f), dest)
                self._decide("reject_file", f"Ignored inbox file {f.name}: unsupported type or larger than "
                                            f"{service.MAX_BYTES} bytes", {"file": f.name})
                continue
            raw = f.read_bytes()
            shutil.move(str(f), dest)
            res = service.submit_incident(raw, source="inbox", filename=f.name)
            self._decide("ingest", f"Ingested {f.name} -> incident {res['incident_id']} ({res['status']})",
                         {"incident_id": res["incident_id"], "status": res["status"]})

    def _start(self, cfg: dict, why: str) -> Optional[str]:
        try:
            rc = RunConfig.model_validate(cfg)
            run_id = self.manager.start(rc)
        except Exception as e:
            self._decide("start_failed", f"Could not start run: {type(e).__name__}: {e}")
            return None
        self.last_start = time.time()
        self.state = f"started {run_id}"
        self._decide("start_run", f"{why} -> started {run_id}", {"run_id": run_id, "config": cfg})
        return run_id

    def _start_incident_run(self, inc: dict, service) -> Optional[str]:
        focus = inc["result"]["focus"]
        cfg = profile_config(self.incident_profile, focus_lines=[f["line"] for f in focus],
                             focus=focus, incident_id=inc["id"])
        cfg.update(mode="autopilot", seed=int(time.time()) % 10_000, trigger="incident")
        run_id = self._start(cfg, f"Incident {inc['id']} queued with {len(focus)} condition(s)")
        service.mark(inc["id"], "started" if run_id else "failed", run_id)
        return run_id

    def _start_scheduled_run(self) -> Optional[str]:
        n = self._cycles_last_24h() + 1
        cfg = profile_config(self.schedule_profile)
        cfg.update(mode="autopilot", seed=int(time.time()) % 10_000, trigger="schedule")
        return self._start(cfg, f"Scheduled hardening cycle {n}/{self.max_cycles} (last 24 h); new seed for new "
                                f"exploration")
