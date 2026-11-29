"""Failure detection from simulation measurements (never from an LLM's opinion).

EpisodeMonitor records the physical state every control step and, at the end of the episode,
classifies the outcome with explicit, documented thresholds.
"""
from __future__ import annotations

import math
from typing import Optional

import mujoco
import numpy as np

from .scenario import Scenario

# ---- Failure thresholds ---------------------------------------------------------------
FALL_UP_Z = 0.5            # torso z-axis vs world up: < 0.5 means tilt > 60 deg
FALL_HEIGHT_M = 0.13       # torso centre below this = collapsed
INSTABILITY_TILT_DEG = 40  # survived, but tilted past this = excessive instability
RECOVERY_TILT_DEG = 15     # recovered when tilt stays below this ...
RECOVERY_ANGVEL = 2.0      # ... and roll/pitch rate below this (rad/s) ...
RECOVERY_HOLD_S = 0.3      # ... for this long
RECOVERY_WINDOW_S = 2.5    # must recover within this many seconds after the push ends
TASK_DISTANCE_M = 2.0      # task: walk 2 m forward within the episode


def tilt_deg(up_z: float) -> float:
    return math.degrees(math.acos(float(np.clip(up_z, -1.0, 1.0))))


class EpisodeMonitor:
    def __init__(self, sc: Scenario, x0: float, record: bool, model: mujoco.MjModel):
        self.sc = sc
        self.x0 = x0
        self.record = record
        self.t: list[float] = []
        self.up: list[float] = []
        self.rp_rate: list[float] = []
        self.frames: list[list] = []
        self.telemetry: list[dict] = []
        self.fell = False
        self.fall_time: Optional[float] = None
        self.fall_cause: Optional[str] = None
        self.state_at_failure: Optional[dict] = None
        self.torso_contact = False
        self.min_height = 10.0
        self.energy_j = 0.0
        self.last_time = 0.0
        self.max_lateral = 0.0
        self.invalid_state = False
        self.aborted = False
        self.nbody = model.nbody

    def observe(self, m, d, push_force, torso, torso_geom, foot_geoms, action, force=False) -> bool:
        up = float(d.xmat[torso][8])
        h = float(d.qpos[2])
        dt = d.time - self.last_time
        self.last_time = d.time
        self.energy_j += float(np.sum(np.abs(d.actuator_force * d.qvel[6:]))) * dt
        self.t.append(float(d.time))
        self.up.append(up)
        self.rp_rate.append(float(np.linalg.norm(d.qvel[3:5])))
        self.min_height = min(self.min_height, h)
        self.max_lateral = max(self.max_lateral, abs(float(d.qpos[1])))
        feet = [0, 0, 0, 0]
        for i in range(d.ncon):
            c = d.contact[i]
            g = {c.geom1, c.geom2}
            if torso_geom in g:
                self.torso_contact = True
            for k, fg in enumerate(foot_geoms):
                if fg in g:
                    feet[k] = 1
        if not self.fell:
            cause = None
            if up < FALL_UP_Z:
                cause = "tilt>60deg"
            elif h < FALL_HEIGHT_M:
                cause = "collapsed"
            elif self.torso_contact:
                cause = "torso_ground_contact"
            if cause:
                self.fell = True
                self.fall_time = float(d.time)
                self.fall_cause = cause
                self.state_at_failure = self._snapshot(d, up, feet)
        if self.record and force:
            pose = np.concatenate([d.xpos, d.xquat], axis=1)[1:]  # skip world body
            self.frames.append([round(float(d.time), 3)] + [round(float(v), 4) for v in pose.ravel()])
            self.telemetry.append({
                "t": round(float(d.time), 3),
                "tilt": round(tilt_deg(up), 2),
                "height": round(h, 3),
                "x": round(float(d.qpos[0]) - self.x0, 3),
                "vx": round(float(d.qvel[0]), 3),
                "push": [round(float(v), 1) for v in push_force[:2]],
                "feet": feet,
                "residual": round(float(np.abs(action).mean()), 3),
            })
        return self.fell

    @staticmethod
    def _snapshot(d, up: float, feet: list) -> dict:
        """Exact robot state at the moment a failure is detected (stored with the experiment)."""
        r = lambda a: [round(float(v), 4) for v in a]  # noqa: E731
        return {"t": round(float(d.time), 3), "torso_pos": r(d.qpos[0:3]), "torso_quat_wxyz": r(d.qpos[3:7]),
                "torso_linvel": r(d.qvel[0:3]), "torso_angvel": r(d.qvel[3:6]), "joint_pos": r(d.qpos[7:]),
                "joint_vel": r(d.qvel[6:]), "tilt_deg": round(tilt_deg(up), 2), "feet_in_contact": list(feet)}

    # ------------------------------------------------------------------------------------
    def _recovery(self) -> list[dict]:
        out = []
        t = np.array(self.t)
        up = np.array(self.up)
        tilt = np.degrees(np.arccos(np.clip(up, -1, 1)))
        rate = np.array(self.rp_rate)
        for p in self.sc.pushes:
            end = p.start_s + p.duration_s
            rec_t = None
            if not (self.fell and self.fall_time is not None and self.fall_time <= end + RECOVERY_WINDOW_S):
                ok = (tilt < RECOVERY_TILT_DEG) & (rate < RECOVERY_ANGVEL)
                idx = np.where(t >= end)[0]
                run_start = None
                for i in idx:
                    if ok[i]:
                        run_start = t[i] if run_start is None else run_start
                        if t[i] - run_start >= RECOVERY_HOLD_S:
                            rec_t = float(run_start - end)
                            break
                    else:
                        run_start = None
                    if t[i] - end > RECOVERY_WINDOW_S + RECOVERY_HOLD_S:
                        break
                if rec_t is not None and rec_t > RECOVERY_WINDOW_S:
                    rec_t = None
            mask = (t >= p.start_s) & (t <= end + RECOVERY_WINDOW_S)
            out.append({"push_end_s": round(end, 3), "recovered": rec_t is not None,
                        "recovery_time_s": None if rec_t is None else round(rec_t, 3),
                        "peak_tilt_deg": round(float(tilt[mask].max()) if mask.any() else 0.0, 2)})
        return out

    def summary(self, d) -> dict:
        up = np.array(self.up)
        tilt = np.degrees(np.arccos(np.clip(up, -1, 1)))
        distance = float(d.qpos[0]) - self.x0
        recov = self._recovery()
        recovered = all(r["recovered"] for r in recov) if recov else True
        task_complete = (distance >= TASK_DISTANCE_M) and not self.fell
        max_tilt = float(tilt.max())
        reason = None
        if self.invalid_state:
            reason = "invalid_state"
        elif self.fell:
            reason = "fall"
        elif not recovered:
            reason = "no_recovery"
        elif not task_complete:
            reason = "task_incomplete"
        elif max_tilt > INSTABILITY_TILT_DEG:
            reason = "instability"
        duration = self.t[-1] if self.t else 0.0
        state = self.state_at_failure
        if reason and state is None and reason != "invalid_state":
            up_end = float(up[-1]) if len(up) else 1.0
            state = self._snapshot(d, up_end, [])
            state["note"] = "end-of-episode state (failure was not a fall)"
        return {
            "passed": reason is None and not self.aborted,
            "failure_reason": reason,
            "fell": self.fell,
            "fall_time_s": self.fall_time,
            "fall_cause": self.fall_cause,
            "distance_m": round(distance, 3),
            "task_complete": task_complete,
            "recovered": recovered,
            "recoveries": recov,
            "max_tilt_deg": round(max_tilt, 2),
            "mean_tilt_deg": round(float(tilt.mean()), 2),
            "min_height_m": round(self.min_height, 3),
            "max_lateral_m": round(self.max_lateral, 3),
            "energy_j": round(self.energy_j, 1),
            "sim_duration_s": round(duration, 3),
            "avg_speed_mps": round(distance / max(duration, 1e-6), 3),
            "aborted": self.aborted,
            "state_at_failure": state,
        }
