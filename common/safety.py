"""Safety guardrails enforced in code: budgets, hard caps, kill switch, path confinement."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field, model_validator

from . import db, paths

# Absolute ceilings. A run config can ask for less, never more.
HARD_CAPS = {
    "max_experiments": 400,
    "max_training_timesteps": 2_000_000,
    "max_training_wall_s": 3600,
    "max_training_attempts": 3,
    "max_run_wall_s": 3 * 3600,
    "max_experiment_retries": 3,
    "max_experiment_wall_s": 60,
    "max_n_envs": 12,
}


class RunConfig(BaseModel):
    """Budget and safety limits for an autonomous run (validated before anything starts)."""

    mode: str = Field("autopilot", pattern="^(autopilot|break)$")
    max_experiments: int = Field(60, ge=4, le=HARD_CAPS["max_experiments"])
    training_timesteps: int = Field(400_000, ge=2_000, le=HARD_CAPS["max_training_timesteps"])
    max_training_wall_s: int = Field(900, ge=10, le=HARD_CAPS["max_training_wall_s"])
    max_training_attempts: int = Field(2, ge=1, le=HARD_CAPS["max_training_attempts"])
    max_run_wall_s: int = Field(3600, ge=60, le=HARD_CAPS["max_run_wall_s"])
    max_experiment_retries: int = Field(2, ge=0, le=HARD_CAPS["max_experiment_retries"])
    max_experiment_wall_s: int = Field(30, ge=2, le=HARD_CAPS["max_experiment_wall_s"])
    n_envs: int = Field(8, ge=1, le=HARD_CAPS["max_n_envs"])
    seed: int = 0
    # Verification gate
    min_improvement: float = Field(0.25, ge=0.0, le=1.0)   # absolute pass-rate gain on failure suite
    max_regression_rate: float = Field(0.10, ge=0.0, le=1.0)
    min_nominal_distance_ratio: float = Field(0.85, ge=0.0, le=1.5)
    verification_seeds: int = Field(2, ge=1, le=5)
    holdout_scenarios: int = Field(12, ge=0, le=60)
    record_traces: bool = True
    # Restrict the search to these disturbance lines (None = all). Used by the demo profile.
    lines: Optional[list[str]] = Field(None, max_length=10)
    # Scenarios to reproduce first (from incident intake); validated again before use.
    focus: list[dict] = Field(default_factory=list, max_length=12)
    incident_id: Optional[str] = Field(None, max_length=80)
    # Fault injection rate for the reliability demo (0 = off).
    chaos_rate: float = Field(0.0, ge=0.0, le=0.5)
    profile: str = Field("default", pattern="^(default|demo|quick|custom)$")
    trigger: str = Field("manual", pattern="^(manual|schedule|incident|cli|api)$")

    @model_validator(mode="after")
    def _check(self):
        if self.lines:
            from orchestrator.search import LINE_BY_NAME
            bad = [l for l in self.lines if l not in LINE_BY_NAME]
            if bad:
                raise ValueError(f"unknown disturbance lines: {bad}")
        if self.training_timesteps * self.max_training_attempts > HARD_CAPS["max_training_timesteps"] * 2:
            raise ValueError("total training budget exceeds hard cap")
        return self


class KillSwitchEngaged(RuntimeError):
    pass


class BudgetExceeded(RuntimeError):
    pass


def kill_state() -> dict:
    return db.get_control("kill_switch", {"engaged": False})


def kill_engaged() -> bool:
    return bool(kill_state().get("engaged"))


def engage_kill(triggered_by: str, reason: str) -> dict:
    st = {"engaged": True, "triggered_by": triggered_by, "reason": reason, "at": time.time()}
    db.set_control("kill_switch", st)
    # File flag: read by training subprocesses which do not share the DB connection.
    kill_flag_path().write_text(f"{triggered_by}: {reason}")
    db.log_event(None, "kill_switch_engaged", f"Kill switch engaged by {triggered_by}: {reason}", "warning",
                 data=st)
    return st


def reset_kill(triggered_by: str) -> dict:
    st = {"engaged": False, "reset_by": triggered_by, "at": time.time()}
    db.set_control("kill_switch", st)
    kp = kill_flag_path()
    if kp.exists():
        kp.unlink()
    db.log_event(None, "kill_switch_reset", f"Kill switch reset by {triggered_by}", "warning", data=st)
    return st


def ensure_not_killed() -> None:
    if kill_engaged():
        raise KillSwitchEngaged("kill switch is engaged; reset it explicitly before starting new work")


def kill_flag_path() -> Path:
    paths.EXPERIMENTS_DIR.mkdir(parents=True, exist_ok=True)
    return paths.EXPERIMENTS_DIR / "KILL_SWITCH"


def confine(p: Path | str, root: Path) -> Path:
    """Resolve a path and require it to be inside one specific directory (used for read endpoints)."""
    rp = Path(p).resolve()
    try:
        rp.relative_to(root.resolve())
    except ValueError:
        raise PermissionError(f"refusing to access {rp}: outside {root}")
    return rp


def safe_path(p: Path | str) -> Path:
    """Resolve a path and refuse anything outside the designated artifact directories."""
    rp = Path(p).resolve()
    for root in paths.ALLOWED_WRITE_ROOTS:
        try:
            rp.relative_to(root.resolve())
            return rp
        except ValueError:
            continue
    raise PermissionError(f"refusing to touch {rp}: outside designated artifact directories")


class Budget:
    """Tracks consumption against a RunConfig. Raises BudgetExceeded when a limit is hit."""

    def __init__(self, cfg: RunConfig, started_at: Optional[float] = None, experiments_used: int = 0,
                 training_steps_used: int = 0, training_attempts_used: int = 0):
        self.cfg = cfg
        self.started_at = started_at if started_at is not None else time.time()
        self.experiments_used = experiments_used
        self.training_steps_used = training_steps_used
        self.training_attempts_used = training_attempts_used

    def experiments_left(self) -> int:
        return self.cfg.max_experiments - self.experiments_used

    def charge_experiment(self) -> None:
        if self.experiments_used >= self.cfg.max_experiments:
            raise BudgetExceeded(f"experiment budget exhausted ({self.cfg.max_experiments})")
        self.experiments_used += 1

    def check_wall(self) -> None:
        if time.time() - self.started_at > self.cfg.max_run_wall_s:
            raise BudgetExceeded(f"run wall-clock budget exceeded ({self.cfg.max_run_wall_s}s)")

    def can_train(self) -> bool:
        return self.training_attempts_used < self.cfg.max_training_attempts

    def snapshot(self) -> dict:
        return {
            "experiments_used": self.experiments_used, "max_experiments": self.cfg.max_experiments,
            "training_steps_used": self.training_steps_used,
            "max_training_steps": self.cfg.training_timesteps * self.cfg.max_training_attempts,
            "training_attempts_used": self.training_attempts_used,
            "max_training_attempts": self.cfg.max_training_attempts,
            "wall_s": round(time.time() - self.started_at, 1), "max_run_wall_s": self.cfg.max_run_wall_s,
            "cost": self.cost.snapshot() if getattr(self, "cost", None) else None,
        }
