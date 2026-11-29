import os
import stat
from pathlib import Path

import pytest
from pydantic import ValidationError

from common import db, paths
from common.safety import (Budget, BudgetExceeded, KillSwitchEngaged, RunConfig, engage_kill, ensure_not_killed,
                           kill_flag_path, reset_kill, safe_path)
from orchestrator import registry
from simulation.policy import file_sha256


def test_run_config_enforces_hard_caps():
    with pytest.raises(ValidationError):
        RunConfig(max_experiments=10_000)
    with pytest.raises(ValidationError):
        RunConfig(training_timesteps=50_000_000)
    with pytest.raises(ValidationError):
        RunConfig(max_training_attempts=50)
    with pytest.raises(ValidationError):
        RunConfig(mode="rm -rf")


def test_budget_enforced():
    b = Budget(RunConfig(max_experiments=4))
    for _ in range(4):
        b.charge_experiment()
    with pytest.raises(BudgetExceeded):
        b.charge_experiment()
    b2 = Budget(RunConfig(max_run_wall_s=60), started_at=0)
    with pytest.raises(BudgetExceeded):
        b2.check_wall()


def test_paths_confined_to_artifact_dirs(tmp_path):
    assert safe_path(paths.TRACES_DIR / "x.json")
    with pytest.raises(PermissionError):
        safe_path(tmp_path / "evil.json")
    with pytest.raises(PermissionError):
        safe_path(paths.TRACES_DIR / ".." / ".." / "outside.txt")


def test_kill_switch_engage_and_reset_are_audited():
    engage_kill("pytest", "testing")
    assert kill_flag_path().exists()
    with pytest.raises(KillSwitchEngaged):
        ensure_not_killed()
    reset_kill("pytest")
    ensure_not_killed()
    types = [e["type"] for e in db.events_since(0, None, 100000)]
    assert "kill_switch_engaged" in types and "kill_switch_reset" in types


def test_baseline_is_immutable_and_integrity_checked():
    row = registry.ensure_baseline()
    f = registry.baseline_file()
    assert not os.access(f, os.W_OK) or not (f.stat().st_mode & stat.S_IWRITE)
    assert registry.ensure_baseline()["sha256"] == row["sha256"]
    # Tamper -> refuse
    os.chmod(f, stat.S_IWRITE | stat.S_IREAD)
    original = f.read_text()
    f.write_text(original + " ")
    with pytest.raises(registry.RegistryError):
        registry.ensure_baseline()
    with pytest.raises(registry.RegistryError):
        registry.load_policy(registry.BASELINE_VERSION)
    f.write_text(original)
    os.chmod(f, stat.S_IREAD)
    assert registry.ensure_baseline()["sha256"] == row["sha256"]


def _fake_candidate(version: str) -> Path:
    d = registry.candidate_dir("run_test", version)
    p = d / "model.zip"
    p.write_bytes(os.urandom(64))
    return p


def test_unverified_candidate_cannot_be_promoted_and_versions_are_write_once():
    registry.ensure_baseline()
    p = _fake_candidate("cand-test-a1")
    registry.register_candidate("cand-test-a1", p, "run_test", registry.BASELINE_VERSION, {})
    with pytest.raises(registry.RegistryError):
        registry.promote("cand-test-a1", "run_test")
    with pytest.raises(registry.RegistryError):
        registry.register_candidate("cand-test-a1", p, "run_test", registry.BASELINE_VERSION, {})
    with pytest.raises(registry.RegistryError):
        registry.register_candidate(registry.BASELINE_VERSION, p, "run_test", registry.BASELINE_VERSION, {})
    registry.record_verification("cand-test-a1", {"passed": False})
    with pytest.raises(registry.RegistryError):
        registry.promote("cand-test-a1", "run_test")


def test_verified_candidate_promotion_preserves_baseline():
    base = registry.ensure_baseline()
    sha_before = file_sha256(registry.baseline_file())
    p = _fake_candidate("cand-test-a2")
    registry.register_candidate("cand-test-a2", p, "run_test", registry.BASELINE_VERSION, {})
    registry.record_verification("cand-test-a2", {"passed": True})
    ptr = registry.promote("cand-test-a2", "run_test")
    assert ptr["baseline_preserved"] == registry.BASELINE_VERSION
    assert file_sha256(registry.baseline_file()) == sha_before == base["sha256"]
    assert registry.current_best() == "cand-test-a2"
    # Checkpoint modified after verification -> refuse
    p3 = _fake_candidate("cand-test-a3")
    registry.register_candidate("cand-test-a3", p3, "run_test", registry.BASELINE_VERSION, {})
    registry.record_verification("cand-test-a3", {"passed": True})
    p3.write_bytes(b"tampered")
    with pytest.raises(registry.RegistryError):
        registry.promote("cand-test-a3", "run_test")
    db.execute("UPDATE policies SET status='verified' WHERE version='cand-test-a2'")
