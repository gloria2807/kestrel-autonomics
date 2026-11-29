"""Run manager: owns the lifecycle of autonomous runs inside the backend process.

* One active run at a time (bounded compute).
* Runs execute in a backend worker thread; training runs in an isolated subprocess.
* Browser refreshes do not affect runs; on backend restart, any run left 'running' is marked
  'interrupted' and can be resumed from its persisted state.
"""
from __future__ import annotations

import threading
import time
from typing import Optional

from common import db, paths
from common.safety import RunConfig, engage_kill, ensure_not_killed, kill_state, reset_kill

from .runner import Orchestrator


HEARTBEAT_STALE_S = 180


class RunManager:
    def __init__(self):
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._orch: Optional[Orchestrator] = None
        self._stop = threading.Event()

    def live_elsewhere(self) -> Optional[str]:
        """A run owned by another process (e.g. the CLI) that is still heartbeating."""
        mine = self.active()
        r = db.one("SELECT id FROM runs WHERE status IN ('running','pending') AND heartbeat > ? AND id != ? "
                   "ORDER BY heartbeat DESC LIMIT 1", (time.time() - HEARTBEAT_STALE_S, mine or ""))
        return r["id"] if r else None

    def recover_after_restart(self) -> list[str]:
        paths.ensure_dirs()
        # Only runs whose owner stopped heartbeating are interrupted; a run live in another process is left alone.
        stale = db.query("SELECT id FROM runs WHERE status IN ('running','pending') AND (heartbeat IS NULL OR heartbeat < ?)",
                         (time.time() - HEARTBEAT_STALE_S,))
        for r in stale:
            db.execute("UPDATE runs SET status='interrupted', updated_at=? WHERE id=?", (time.time(), r["id"]))
            db.execute("UPDATE experiments SET status='cancelled', error='backend restarted' "
                       "WHERE run_id=? AND status IN ('pending','running')", (r["id"],))
            db.log_event(r["id"], "run_interrupted", "Backend restarted while this run was active; "
                         "marked interrupted (resumable)", "warning")
        return [r["id"] for r in stale]

    def active(self) -> Optional[str]:
        if self._thread and self._thread.is_alive() and self._orch:
            return self._orch.run_id
        return None

    def active_orchestrator(self) -> Optional[Orchestrator]:
        return self._orch if self.active() else None

    def start(self, cfg: RunConfig, resume_id: Optional[str] = None) -> str:
        with self._lock:
            ensure_not_killed()
            if self.active():
                raise RuntimeError(f"run {self.active()} is already active; stop it or wait for it to finish")
            other = self.live_elsewhere()
            if other and other != resume_id:
                raise RuntimeError(f"run {other} is active in another Kestrel process; one run at a time")
            self._stop = threading.Event()
            run_id = resume_id or db.new_id("run")
            if resume_id:
                row = db.one("SELECT * FROM runs WHERE id=?", (resume_id,))
                if not row:
                    raise KeyError(resume_id)
                if row["status"] not in ("interrupted", "killed", "failed"):
                    raise RuntimeError(f"run {resume_id} is '{row['status']}', not resumable")
                cfg = RunConfig.model_validate_json(row["config_json"])
            self._orch = Orchestrator(run_id, cfg, self._stop, resume=bool(resume_id))
            self._thread = threading.Thread(target=self._orch.run, name=f"kestrel-{run_id}", daemon=True)
            self._thread.start()
            return run_id

    def kill(self, triggered_by: str, reason: str) -> dict:
        st = engage_kill(triggered_by, reason)
        self._stop.set()
        orch = self._orch
        if orch:
            orch._terminate_training()
            db.log_event(orch.run_id, "kill_requested", f"Kill switch: stop requested by {triggered_by}", "warning",
                         data=st)
        return st

    def reset_kill(self, triggered_by: str) -> dict:
        if self.active():
            raise RuntimeError("cannot reset kill switch while a run is still shutting down")
        return reset_kill(triggered_by)

    def wait(self, timeout: Optional[float] = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def status(self) -> dict:
        return {"active_run": self.active(), "kill_switch": kill_state()}


manager = RunManager()
