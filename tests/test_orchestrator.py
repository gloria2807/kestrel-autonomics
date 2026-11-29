"""Orchestrator lifecycle: budgets, kill switch, interruption/resume, retries, training, verification, report."""
import json
import threading
import time
from pathlib import Path

import pytest

from common import db, paths
from common.safety import KillSwitchEngaged, RunConfig, engage_kill, reset_kill
from orchestrator import registry, runner
from orchestrator.manager import RunManager
from orchestrator.runner import Orchestrator

FAST = dict(record_traces=False, verification_seeds=1, holdout_scenarios=0, n_envs=1)


def _search_rows(run_id):
    return db.query("SELECT * FROM experiments WHERE run_id=? AND kind='search' ORDER BY idx", (run_id,))


def _types(run_id):
    return [e["type"] for e in db.events_since(0, run_id, 100000)]


def test_break_run_respects_experiment_budget_and_writes_report():
    registry.ensure_baseline()
    cfg = RunConfig(mode="break", max_experiments=7, **FAST)
    rid = db.new_id("run")
    status = Orchestrator(rid, cfg).run()
    assert status == "completed"
    rows = _search_rows(rid)
    assert len(rows) == 7
    assert all(r["status"] in ("passed", "failed") for r in rows)
    assert any(r["status"] == "failed" for r in rows)          # max-severity probes break the robot
    assert all(r["policy_version"] == registry.BASELINE_VERSION for r in rows)
    run = db.one("SELECT * FROM runs WHERE id=?", (rid,))
    rep = json.loads(Path(run["report_path"]).read_text())
    assert rep["search"]["experiments"] == 7 and rep["search"]["failures"] >= 1
    assert Path(run["report_path"]).with_suffix(".md").exists()
    t = _types(rid)
    for needed in ("run_started", "stage", "decision", "experiment_started", "failure_detected", "report_ready", "run_finished"):
        assert needed in t
    # Every failure stores the exact scenario and failure reason.
    f = next(r for r in rows if r["status"] == "failed")
    assert json.loads(f["scenario_json"]) and f["failure_reason"] and json.loads(f["metrics_json"])["distance_m"] is not None


def test_run_wall_clock_budget_stops_run(monkeypatch):
    cfg = RunConfig(mode="break", max_experiments=40, max_run_wall_s=60, **FAST)
    rid = db.new_id("run")
    o = Orchestrator(rid, cfg)
    o.budget.started_at = time.time() - 59.5      # nearly out of wall clock
    assert o.run() == "budget_exhausted"
    assert len(_search_rows(rid)) < 40
    assert "budget_exhausted" in _types(rid)


def test_kill_switch_stops_run_and_blocks_new_runs():
    registry.ensure_baseline()
    mgr = RunManager()
    rid = mgr.start(RunConfig(mode="break", max_experiments=200, **FAST))
    deadline = time.time() + 30
    while len(_search_rows(rid)) < 3 and time.time() < deadline:
        time.sleep(0.05)
    mgr.kill("pytest", "test kill")
    mgr.wait(30)
    killed_at = db.get_control("kill_switch")["at"]
    run = db.one("SELECT * FROM runs WHERE id=?", (rid,))
    assert run["status"] == "killed"
    late = [r for r in _search_rows(rid) if (r["created_at"] or 0) > killed_at + 0.5]
    assert not late, "no experiments may be launched after the kill switch"
    assert not db.query("SELECT 1 FROM experiments WHERE run_id=? AND status IN ('pending','running')", (rid,))
    with pytest.raises(KillSwitchEngaged):
        mgr.start(RunConfig(mode="break", max_experiments=5, **FAST))
    assert "run_killed" in _types(rid)
    mgr.reset_kill("pytest")
    rid2 = mgr.start(RunConfig(mode="break", max_experiments=4, **FAST))
    mgr.wait(60)
    assert db.one("SELECT status FROM runs WHERE id=?", (rid2,))["status"] == "completed"


def test_interrupted_run_is_detected_and_resumable():
    registry.ensure_baseline()
    cfg = RunConfig(mode="break", max_experiments=12, **FAST)
    rid = db.new_id("run")
    o = Orchestrator(rid, cfg)
    stop = threading.Event()
    o.stop_event = stop
    # Simulate a crash: run the baseline + 5 search experiments, then abandon the process state.
    o.set_status("running")
    o.stage_baseline()
    orig = o.budget.charge_experiment
    count = {"n": 0}

    def charge():
        count["n"] += 1
        if count["n"] > 5:
            raise SystemExit("simulated crash")
        orig()
    o.budget.charge_experiment = charge
    with pytest.raises(SystemExit):
        o.stage_search()
    assert db.one("SELECT status FROM runs WHERE id=?", (rid,))["status"] == "running"
    db.execute("UPDATE runs SET heartbeat=? WHERE id=?", (time.time() - 3600, rid))  # the crashed owner stopped beating
    mgr = RunManager()
    assert rid in mgr.recover_after_restart()
    assert db.one("SELECT status FROM runs WHERE id=?", (rid,))["status"] == "interrupted"
    mgr.start(RunConfig(), resume_id=rid)
    mgr.wait(120)
    run = db.one("SELECT * FROM runs WHERE id=?", (rid,))
    assert run["status"] == "completed"
    rows = _search_rows(rid)
    assert len([r for r in rows if r["status"] in ("passed", "failed")]) == 12     # budget honoured across resume
    assert len(db.query("SELECT 1 FROM experiments WHERE run_id=? AND kind='baseline'", (rid,))) == 3  # not rerun
    assert "run_interrupted" in _types(rid)


def test_experiment_errors_are_retried_bounded_and_surfaced(monkeypatch):
    calls = {"n": 0}
    real = runner.run_episode

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] % 2 == 1:
            raise RuntimeError("transient simulator fault")
        return real(*a, **k)
    monkeypatch.setattr(runner, "run_episode", flaky)
    rid = db.new_id("run")
    status = Orchestrator(rid, RunConfig(mode="break", max_experiments=4, max_experiment_retries=1, **FAST)).run()
    assert status == "completed"
    assert "experiment_error" in _types(rid)
    rows = _search_rows(rid)
    assert all(r["attempts"] == 2 for r in rows)

    def broken(*a, **k):
        raise RuntimeError("permanent fault")
    monkeypatch.setattr(runner, "run_episode", broken)
    rid2 = db.new_id("run")
    Orchestrator(rid2, RunConfig(mode="break", max_experiments=4, max_experiment_retries=1, **FAST)).run()
    errs = db.query("SELECT * FROM experiments WHERE run_id=? AND status='error'", (rid2,))
    assert errs and all("permanent fault" in e["error"] for e in errs)


def _autopilot(monkeypatch, gate_passes: bool):
    """Autopilot with real search + verification, training replaced by a stub that writes a real (untrained)
    PPO checkpoint, and the gate forced to a fixed outcome to exercise both decision branches."""
    from stable_baselines3 import PPO
    from simulation.env import KestrelEnv
    from training.train import zero_residual_init

    def fake_train(self, version, attempt, targets, passed, steps, init_from, parent):
        out = runner.registry.candidate_dir(self.run_id, version)
        m = PPO("MlpPolicy", KestrelEnv(), n_steps=64, device="cpu")
        zero_residual_init(m)
        m.save(str(out / "model.zip"))
        db.execute("INSERT INTO training_jobs(id, run_id, attempt, status, policy_version, config_json, result_json, "
                   "started_at, finished_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   (db.new_id("train"), self.run_id, attempt, "completed", version,
                    db.dumps({"out_dir": str(out)}), db.dumps({"timesteps": 0}), time.time(), time.time()))
        runner.registry.register_candidate(version, out / "model.zip", self.run_id, parent, {"stub": True})
        return str(out / "model.zip")

    real_gate = runner.evaluate_gate

    def gate(pairs, cfg):
        g = real_gate(pairs, cfg)
        g["passed"] = gate_passes
        return g
    monkeypatch.setattr(Orchestrator, "train", fake_train)
    monkeypatch.setattr(runner, "evaluate_gate", gate)
    rid = db.new_id("run")
    cfg = RunConfig(mode="autopilot", max_experiments=12, max_training_attempts=2, **FAST)
    return rid, Orchestrator(rid, cfg).run()


def test_autopilot_rejects_failed_candidate_and_preserves_baseline(monkeypatch):
    rid, status = _autopilot(monkeypatch, gate_passes=False)
    assert status == "completed"
    t = _types(rid)
    assert t.count("candidate_rejected") == 2                    # bounded retries
    assert "candidate_promoted" not in t
    cands = db.query("SELECT * FROM policies WHERE run_id=?", (rid,))
    assert cands and all(c["status"] == "rejected" for c in cands)
    rep = json.loads(Path(db.one("SELECT report_path FROM runs WHERE id=?", (rid,))["report_path"]).read_text())
    assert rep["decision"]["promoted"] is None
    # verification ran both policies on identical scenarios
    v = db.query("SELECT policy_version, scenario_key FROM experiments WHERE run_id=? AND kind LIKE 'verify_%'", (rid,))
    keys_b = {r["scenario_key"] for r in v if r["policy_version"] == registry.BASELINE_VERSION}
    keys_c = {r["scenario_key"] for r in v if r["policy_version"] != registry.BASELINE_VERSION}
    assert keys_b and keys_b == keys_c


def test_autopilot_promotes_only_verified_candidate(monkeypatch):
    rid, status = _autopilot(monkeypatch, gate_passes=True)
    assert status == "completed"
    t = _types(rid)
    assert t.count("candidate_promoted") == 1 and "candidate_rejected" not in t
    promoted = db.query("SELECT * FROM policies WHERE run_id=? AND status='promoted'", (rid,))
    assert len(promoted) == 1
    assert registry.ensure_baseline()["status"] == "immutable"


def test_retry_adapts_training_mix_to_why_the_gate_failed(monkeypatch):
    """Rejected for regressions -> the retry rehearses passing scenarios and stays nearer the baseline."""
    seen_mix = []
    real_gate = runner.evaluate_gate

    def gate(pairs, cfg):
        g = real_gate(pairs, cfg)
        g["passed"] = False
        for c in g["checks"]:
            c["passed"] = c["name"] != "regression_suite"
        return g
    monkeypatch.setattr(runner, "evaluate_gate", gate)

    def fake_train(self, version, attempt, targets, passed, steps, init_from, parent):
        seen_mix.append(dict(self._mix))
        from stable_baselines3 import PPO
        from simulation.env import KestrelEnv
        from training.train import zero_residual_init
        out = runner.registry.candidate_dir(self.run_id, version)
        m = PPO("MlpPolicy", KestrelEnv(), n_steps=64, device="cpu")
        zero_residual_init(m)
        m.save(str(out / "model.zip"))
        db.execute("INSERT INTO training_jobs(id, run_id, attempt, status, policy_version, config_json, result_json, "
                   "started_at, finished_at) VALUES (?,?,?,?,?,?,?,?,?)",
                   (db.new_id("train"), self.run_id, attempt, "completed", version, db.dumps({"out_dir": str(out)}),
                    db.dumps({"timesteps": 0}), time.time(), time.time()))
        runner.registry.register_candidate(version, out / "model.zip", self.run_id, parent, {"stub": True})
        return str(out / "model.zip")
    monkeypatch.setattr(Orchestrator, "train", fake_train)
    rid = db.new_id("run")
    Orchestrator(rid, RunConfig(mode="autopilot", max_experiments=12, max_training_attempts=2, **FAST)).run()
    assert len(seen_mix) == 2
    assert seen_mix[0]["p_passed"] < seen_mix[1]["p_passed"]
    assert seen_mix[1]["residual_penalty"] > seen_mix[0]["residual_penalty"]
    dec = [e for e in db.events_since(0, rid, 10000) if e["type"] == "decision" and "Retrying" in e["message"]]
    assert dec and "previously passing" in dec[0]["message"]
