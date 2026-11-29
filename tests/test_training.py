"""Real PPO training job lifecycle (small budget) and kill-file interruption."""
import json
import subprocess
import sys
from pathlib import Path

from common import paths
from simulation.env import KestrelEnv
from simulation.policy import BaselinePolicy, PPOResidualPolicy, run_episode
from simulation.scenario import Scenario

REPO = Path(__file__).resolve().parent.parent
FAIL = [{"pushes": [{"magnitude_n": 180, "direction_deg": 90, "start_s": 2.0, "duration_s": 0.15}]}]


def _job(tmp: Path, steps: int, kill: bool = False) -> dict:
    out = paths.CANDIDATES_DIR / "pytest" / tmp.name
    kill_file = tmp / "KILL"
    if kill:
        kill_file.write_text("pytest")
    cfg = {"out_dir": str(out), "kill_file": str(kill_file), "max_wall_s": 120, "total_timesteps": steps,
           "failures": FAIL, "passed": [], "n_envs": 1, "seed": 0, "n_steps": 256, "batch_size": 128}
    p = tmp / "job.json"
    p.write_text(json.dumps(cfg))
    r = subprocess.run([sys.executable, "-m", "training.train", "--config", str(p)], cwd=REPO,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    return json.loads((out / "result.json").read_text()) | {"out": out}


def test_training_job_produces_checkpoint_and_real_progress(tmp_path):
    res = _job(tmp_path, 1024)
    assert res["status"] == "completed" and res["timesteps"] >= 1024
    prog = [json.loads(l) for l in (res["out"] / "progress.jsonl").read_text().splitlines()]
    assert prog and prog[-1]["timesteps"] == res["timesteps"]
    pol = PPOResidualPolicy(Path(res["model_path"]), "cand-pytest")
    m = run_episode(pol, Scenario()).metrics
    assert "passed" in m


def test_training_stops_on_kill_switch_and_saves_nothing(tmp_path):
    res = _job(tmp_path, 50_000, kill=True)
    assert res["status"] == "stopped:kill_switch"
    assert res["model_path"] is None and res["timesteps"] < 50_000


def test_fresh_candidate_reproduces_baseline_exactly():
    """Fine-tuning starts from the baseline: the zero-initialised residual network acts identically."""
    from stable_baselines3 import PPO
    from training.train import zero_residual_init

    m = PPO("MlpPolicy", KestrelEnv(), n_steps=64, device="cpu", seed=0)
    zero_residual_init(m)

    class P:
        version = "fresh"

        def act(self, obs):
            return m.predict(obs, deterministic=True)[0]
    from simulation.scenario import Push
    sc = Scenario(pushes=[Push(120, 90, 2.0, 0.15)])
    assert run_episode(P(), sc).metrics == run_episode(BaselinePolicy(), sc).metrics
