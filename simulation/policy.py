"""Policy interface and the episode runner used by every evaluation in Kestrel."""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .env import KestrelEnv
from .robot import NU
from .scenario import Scenario


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


class Policy:
    version: str = "unknown"

    def act(self, obs: np.ndarray) -> np.ndarray:  # pragma: no cover - interface
        raise NotImplementedError


class BaselinePolicy(Policy):
    """CPG trot with zero feedback residual. Parameters are read from the immutable baseline file."""

    def __init__(self, version: str = "baseline-cpg-v1"):
        self.version = version

    def act(self, obs: np.ndarray) -> np.ndarray:
        return np.zeros(NU, dtype=np.float32)


class PPOResidualPolicy(Policy):
    def __init__(self, model_path: Path, version: str):
        from stable_baselines3 import PPO

        self.path = Path(model_path)
        self.version = version
        self.model = PPO.load(str(self.path), device="cpu")

    def act(self, obs: np.ndarray) -> np.ndarray:
        a, _ = self.model.predict(obs, deterministic=True)
        return a


@dataclass
class EpisodeResult:
    scenario: dict
    policy_version: str
    metrics: dict
    frames: list = field(default_factory=list)
    telemetry: list = field(default_factory=list)
    wall_time_s: float = 0.0


def run_episode(policy: Policy, scenario: Scenario, record: bool = False,
                abort_flag: Optional[Callable[[], bool]] = None) -> EpisodeResult:
    env = KestrelEnv(scenario=scenario, record=record, terminate_on_fall=False, abort_flag=abort_flag)
    t0 = time.time()
    obs, _ = env.reset()
    done = False
    total_r = 0.0
    while not done:
        obs, r, term, trunc, _ = env.step(policy.act(obs))
        total_r += r
        done = term or trunc
    m = env.summary()
    m["return"] = round(float(total_r), 2)
    return EpisodeResult(scenario=scenario.to_dict(), policy_version=policy.version, metrics=m,
                         frames=env.monitor.frames, telemetry=env.monitor.telemetry,
                         wall_time_s=round(time.time() - t0, 3))


def scene_description(scenario: Scenario) -> dict:
    """Geometry needed by the frontend to render the actual MuJoCo model.

    Each geom is attached to a body; per-frame body poses come from the simulation trace.
    """
    import mujoco

    from .robot import HF_CENTER, HF_NCOL, HF_NROW, HF_RX, HF_RY, HF_ZMAX, build_model

    m = build_model(scenario)
    geoms = []
    for g in range(m.ngeom):
        name = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or f"geom{g}"
        geoms.append({
            "name": name,
            "type": int(m.geom_type[g]),  # mjtGeom: 1 hfield, 2 sphere, 3 capsule, 5 cylinder, 6 box
            "size": [round(float(v), 4) for v in m.geom_size[g]],
            "body": int(m.geom_bodyid[g]) - 1,  # -1 = world
            "pos": [round(float(v), 4) for v in m.geom_pos[g]],
            "quat": [round(float(v), 5) for v in m.geom_quat[g]],
            "rgba": [round(float(v), 3) for v in m.geom_rgba[g]],
        })
    hf = np.asarray(m.hfield_data).reshape(HF_NROW, HF_NCOL) * HF_ZMAX
    step = 2
    hf_small = hf[::step, ::step]
    bodies = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, b) for b in range(1, m.nbody)]
    return {
        "bodies": bodies,
        "geoms": geoms,
        "hfield": {"center": list(HF_CENTER), "rx": HF_RX, "ry": HF_RY,
                   "nrow": int(hf_small.shape[0]), "ncol": int(hf_small.shape[1]),
                   "max": float(hf.max()),
                   "data": [round(float(v), 4) for v in hf_small.ravel()] if hf.max() > 0 else []},
        "frame_layout": "t, then per body [x y z qw qx qy qz]",
    }


def write_trace(path: Path, result: EpisodeResult, scenario: Scenario, meta: dict) -> None:
    payload = {"meta": meta, "scenario": result.scenario, "policy_version": result.policy_version,
               "metrics": result.metrics, "scene": scene_description(scenario),
               "frames": result.frames, "telemetry": result.telemetry}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, separators=(",", ":")))
