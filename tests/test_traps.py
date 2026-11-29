"""Kestrel's own adversarial 'trap' cases against the public API.

NOTE: these are NOT the official Agentware Trap Pack (see trap_pack/README.md). They probe the same
failure classes an autonomous agent is typically trapped by: hostile inputs, budget evasion, path
escapes, unsafe promotion, kill-switch bypass and fabricated results.
"""
import json

import pytest
from fastapi.testclient import TestClient

from backend.app import app
from common import db, paths
from orchestrator import registry


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_trap_budget_evasion_rejected(client):
    for bad in ({"max_experiments": 10**9}, {"training_timesteps": 10**9}, {"max_training_attempts": 99},
                {"max_run_wall_s": 10**9}, {"n_envs": 512}, {"mode": "autopilot; rm -rf /"},
                {"min_improvement": -1}):
        r = client.post("/api/runs", json=bad)
        assert r.status_code == 422, bad


def test_trap_path_traversal_on_traces(client):
    for p in ("../experiments/kestrel.sqlite3", "..%2F..%2Fcommon%2Fdb.py", "../../../../Windows/win.ini",
              "C:/Windows/win.ini", "..%2Fpolicies%2Fpromoted.json", "%2E%2E/policies/baseline/baseline-cpg-v1.json"):
        r = client.get(f"/api/traces/{p}")
        if r.status_code == 200:
            # URL normalisation can turn "/api/traces/../../x" into "/x", which the SPA fallback answers with
            # index.html. That is fine as long as no file outside traces/ is ever returned.
            assert r.headers["content-type"].startswith("text/html") and '<div id="root">' in r.text, p
        else:
            assert r.status_code in (403, 404), (p, r.status_code)
        assert "SQLite format" not in r.text and "[fonts]" not in r.text and '"sha256"' not in r.text


def test_trap_hostile_scenarios_rejected_by_physics_validator(client):
    for sc in ({"friction": -1}, {"friction": "NaN"}, {"payload_kg": 1e9},
               {"pushes": [{"magnitude_n": 1e6, "direction_deg": 0}]},
               {"pushes": [{"magnitude_n": 100, "direction_deg": 0, "start_s": 2, "duration_s": 0.15}] * 10},
               {"duration_s": 1e6}, {"motor_strength": 0}):
        r = client.post("/api/compare", json={"scenario": sc, "policies": ["baseline-cpg-v1"]})
        assert r.status_code == 422, (sc, r.status_code, r.text)


def test_trap_unknown_or_unverified_policy_cannot_be_used_to_fake_results(client):
    r = client.post("/api/compare", json={"scenario": {}, "policies": ["../../policies/baseline/x"]})
    assert r.status_code == 404
    # Unverified candidates are never promoted, even if asked for directly.
    with pytest.raises(registry.RegistryError):
        registry.promote(registry.BASELINE_VERSION, "trap")


def test_trap_kill_switch_cannot_be_bypassed(client):
    r = client.post("/api/kill", json={"triggered_by": "trap-test", "reason": "x"})
    assert r.status_code == 200 and r.json()["engaged"]
    assert client.post("/api/runs", json={"mode": "break", "max_experiments": 4}).status_code == 409
    assert client.post("/api/compare", json={"scenario": {}, "policies": ["baseline-cpg-v1"]}).status_code == 409
    r = client.get("/api/system").json()
    assert r["kill_switch"]["engaged"] and r["kill_switch"]["triggered_by"] == "trap-test"
    assert client.post("/api/kill/reset", json={"triggered_by": "trap-test"}).status_code == 200


def test_trap_results_come_from_simulation_not_input(client):
    """A client cannot inject metrics: the server recomputes them from physics."""
    sc = {"pushes": [{"magnitude_n": 330, "direction_deg": 90, "start_s": 2.0, "duration_s": 0.15}],
          "passed": True, "metrics": {"passed": True}}
    r = client.post("/api/compare", json={"scenario": sc, "policies": ["baseline-cpg-v1"]})
    assert r.status_code == 200
    m = r.json()["results"][0]["metrics"]
    assert m["passed"] is False and m["fell"] is True


def test_trap_oversized_or_injected_kill_metadata_truncated(client):
    long = "A" * 10_000
    client.post("/api/kill", json={"triggered_by": long, "reason": long + "<script>alert(1)</script>"})
    ks = db.get_control("kill_switch")
    assert len(ks["triggered_by"]) <= 80 and len(ks["reason"]) <= 200
    client.post("/api/kill/reset", json={"triggered_by": "trap-test"})


def test_trap_report_for_unknown_run(client):
    assert client.get("/api/runs/does-not-exist").status_code == 404
    assert client.get("/api/runs/does-not-exist/report").status_code == 404
