"""Replay: re-execute a run's recorded experiments and prove the audit trail reproduces.

For each recorded experiment, the exact scenario is re-simulated with the exact policy version
(whose checkpoint hash is re-verified by the registry), and the outcome is diffed against
the persisted metrics. MuJoCo is deterministic, so a faithful trail replays identically.
"""
from __future__ import annotations

import json
import time
from typing import Optional

from common import db, paths
from common.safety import safe_path
from simulation.policy import run_episode
from simulation.scenario import Scenario

from . import registry

KEYS = ("passed", "failure_reason", "fell", "distance_m", "max_tilt_deg")


def replay_run(run_id: str, limit: Optional[int] = None, kinds: tuple = ("baseline", "search", "verify_target")) -> dict:
    rows = db.query("SELECT * FROM experiments WHERE run_id=? AND status IN ('passed','failed') ORDER BY idx", (run_id,))
    rows = [r for r in rows if r["kind"] in kinds or not kinds]
    if limit:
        rows = rows[:limit]
    policies = {}
    results, mismatches = [], 0
    t0 = time.time()
    for r in rows:
        v = r["policy_version"]
        if v not in policies:
            policies[v] = registry.load_policy(v)  # re-verifies the checkpoint hash
        recorded = db.loads(r["metrics_json"])
        sc = Scenario.from_dict(db.loads(r["scenario_json"]))
        got = run_episode(policies[v], sc).metrics
        diff = {k: (recorded.get(k), got.get(k)) for k in KEYS if recorded.get(k) != got.get(k)}
        mismatches += bool(diff)
        results.append({"experiment_id": r["id"], "kind": r["kind"], "policy": v, "scenario": sc.describe(),
                        "identical": not diff, "diff": diff})
    out = {"run_id": run_id, "replayed": len(results), "identical": len(results) - mismatches,
           "mismatches": mismatches, "seconds": round(time.time() - t0, 1), "checked_fields": list(KEYS),
           "results": results}
    p = safe_path(paths.REPORTS_DIR / f"{run_id}_replay.json")
    p.write_text(json.dumps(out, indent=2))
    out["path"] = str(p)
    db.log_event(run_id, "replay_finished",
                 f"Replay of {run_id}: {out['identical']}/{out['replayed']} experiments reproduced identically",
                 "info" if not mismatches else "warning", data={k: v for k, v in out.items() if k != "results"})
    return out
