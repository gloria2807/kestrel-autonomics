"""PPO fine-tuning job. Runs as an isolated subprocess:

    python -m training.train --config <job.json>

The job config names the failure scenarios, the budget, the output directory and a kill-flag
file. Progress is appended to <out>/progress.jsonl so the orchestrator can stream it.
Every number written there comes from SB3's actual rollouts; nothing is synthesised.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from stable_baselines3 import PPO  # noqa: E402
from stable_baselines3.common.callbacks import BaseCallback  # noqa: E402
from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv, VecMonitor  # noqa: E402

from simulation.env import KestrelEnv  # noqa: E402
from training.scenario_pool import ScenarioPool  # noqa: E402


class KestrelCallback(BaseCallback):
    def __init__(self, out_dir: Path, kill_file: Path, max_wall_s: float, total_steps: int):
        super().__init__()
        self.out_dir = out_dir
        self.kill_file = kill_file
        self.max_wall_s = max_wall_s
        self.total_steps = total_steps
        self.t0 = time.time()
        self.progress = out_dir / "progress.jsonl"
        self.stop_reason = None
        self.ep_returns: list[float] = []
        self.ep_lengths: list[int] = []
        self.ep_falls: list[int] = []

    def _on_step(self) -> bool:
        for info, done in zip(self.locals.get("infos", []), self.locals.get("dones", [])):
            if done and "episode" in info:
                self.ep_returns.append(float(info["episode"]["r"]))
                self.ep_lengths.append(int(info["episode"]["l"]))
                self.ep_falls.append(0 if info.get("TimeLimit.truncated", False) else 1)
        if self.kill_file.exists():
            self.stop_reason = "kill_switch"
            return False
        if time.time() - self.t0 > self.max_wall_s:
            self.stop_reason = "wall_clock_budget"
            return False
        return True

    def _on_rollout_end(self) -> None:
        n = len(self.ep_returns)
        rec = {
            "t_wall_s": round(time.time() - self.t0, 1),
            "timesteps": int(self.num_timesteps),
            "total_timesteps": self.total_steps,
            "episodes": n,
            "mean_return": round(float(np.mean(self.ep_returns[-50:])), 3) if n else None,
            "mean_ep_len": round(float(np.mean(self.ep_lengths[-50:])), 1) if n else None,
            "fall_rate": round(float(np.mean(self.ep_falls[-50:])), 3) if n else None,
        }
        logger_vals = getattr(self.model.logger, "name_to_value", {})
        for k in ("train/approx_kl", "train/entropy_loss", "train/value_loss", "train/std"):
            if k in logger_vals:
                rec[k.split("/")[1]] = round(float(logger_vals[k]), 5)
        with open(self.progress, "a") as f:
            f.write(json.dumps(rec) + "\n")


def make_env(pool: ScenarioPool, rank: int, seed: int, residual_penalty: float = 0.02):
    def _f():
        env = KestrelEnv(scenario_sampler=pool, terminate_on_fall=True, residual_penalty=residual_penalty)
        env.reset(seed=seed + rank)
        return env
    return _f


def zero_residual_init(model: PPO) -> None:
    """Make the fresh network reproduce the baseline exactly: mean residual = 0."""
    import torch

    with torch.no_grad():
        model.policy.action_net.weight.zero_()
        model.policy.action_net.bias.zero_()


def train(cfg: dict) -> dict:
    out = Path(cfg["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    kill_file = Path(cfg["kill_file"])
    pool = ScenarioPool(cfg["failures"], cfg.get("passed", []), p_failure=cfg.get("p_failure", 0.65),
                        p_passed=cfg.get("p_passed", 0.2))
    n_envs = int(cfg.get("n_envs", max(1, min(8, (os.cpu_count() or 2) - 2))))
    seed = int(cfg.get("seed", 0))
    fns = [make_env(pool, i, seed, float(cfg.get("residual_penalty", 0.02))) for i in range(n_envs)]
    venv = SubprocVecEnv(fns, start_method="spawn") if n_envs > 1 else DummyVecEnv(fns)
    venv = VecMonitor(venv)
    total = int(cfg["total_timesteps"])
    init_from = cfg.get("init_from")
    if init_from:
        model = PPO.load(init_from, env=venv, device="cpu")
    else:
        model = PPO("MlpPolicy", venv, device="cpu", seed=seed, verbose=0,
                    n_steps=int(cfg.get("n_steps", 512)), batch_size=int(cfg.get("batch_size", 1024)),
                    n_epochs=int(cfg.get("n_epochs", 8)), learning_rate=float(cfg.get("learning_rate", 3e-4)),
                    gamma=0.99, gae_lambda=0.95, clip_range=0.2, ent_coef=0.0, max_grad_norm=0.5,
                    policy_kwargs=dict(net_arch=dict(pi=[128, 128], vf=[128, 128]),
                                       log_std_init=float(cfg.get("log_std_init", -1.2))))
        zero_residual_init(model)
    cb = KestrelCallback(out, kill_file, float(cfg["max_wall_s"]), total)
    t0 = time.time()
    status = "completed"
    try:
        model.learn(total_timesteps=total, callback=cb, progress_bar=False)
        if cb.stop_reason:
            status = "stopped:" + cb.stop_reason
    finally:
        venv.close()
    model_path = out / "model.zip"
    if status != "stopped:kill_switch":
        model.save(str(model_path))
    result = {"status": status, "timesteps": int(model.num_timesteps), "wall_s": round(time.time() - t0, 1),
              "n_envs": n_envs, "model_path": str(model_path) if model_path.exists() else None}
    (out / "result.json").write_text(json.dumps(result, indent=2))
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    cfg = json.loads(Path(args.config).read_text())
    res = train(cfg)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
