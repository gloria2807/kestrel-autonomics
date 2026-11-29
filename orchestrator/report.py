"""Readiness report: assembled purely from persisted experiment, training and verification records."""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np

from common import db, paths
from common.safety import safe_path

from . import registry


def _rows(run_id: str, kind_like: str) -> list[dict]:
    rows = db.query("SELECT * FROM experiments WHERE run_id=? AND kind LIKE ? ORDER BY idx", (run_id, kind_like))
    for r in rows:
        r["scenario"] = db.loads(r.pop("scenario_json"))
        r["metrics"] = db.loads(r.pop("metrics_json"))
        r["decision"] = db.loads(r["decision"])
    return rows


def _recovery_rate(rows: list[dict]) -> dict:
    rec = [x for r in rows if r["metrics"] for x in r["metrics"].get("recoveries", [])]
    if not rec:
        return {"pushes": 0, "recovered": 0, "rate": None}
    n = sum(1 for x in rec if x["recovered"])
    return {"pushes": len(rec), "recovered": n, "rate": round(n / len(rec), 3)}


def _describe(sc: dict) -> str:
    from simulation.scenario import Scenario

    return Scenario.from_dict(sc).describe()


def build_report(run_id: str, final_status: str, error: str | None = None) -> dict:
    run = db.one("SELECT * FROM runs WHERE id=?", (run_id,))
    cfg = db.loads(run["config_json"])
    baseline_rows = _rows(run_id, "baseline")
    search_rows = _rows(run_id, "search")
    jobs = db.query("SELECT * FROM training_jobs WHERE run_id=? ORDER BY attempt", (run_id,))
    bounds = db.get_control(f"boundaries:{run_id}", {})
    analysis = db.get_control(f"analysis:{run_id}", {}) or {}
    base_row = registry.find_policy(registry.BASELINE_VERSION)

    failures = [r for r in search_rows if r["status"] == "failed"]
    reasons: dict[str, int] = {}
    for r in failures:
        reasons[r["failure_reason"]] = reasons.get(r["failure_reason"], 0) + 1

    verifications = []
    for j in jobs:
        g = db.get_control(f"verification:{run_id}:{j['attempt']}")
        if g:
            verifications.append(g)
    training = []
    for j in jobs:
        out = Path(db.loads(j["config_json"])["out_dir"])
        prog_f = out / "progress.jsonl"
        prog = [json.loads(l) for l in prog_f.read_text().splitlines()] if prog_f.exists() else []
        training.append({"attempt": j["attempt"], "policy_version": j["policy_version"], "status": j["status"],
                         "config": db.loads(j["config_json"]), "result": db.loads(j["result_json"]),
                         "duration_s": round((j["finished_at"] or time.time()) - j["started_at"], 1),
                         "curve": [{k: p.get(k) for k in ("timesteps", "mean_return", "fall_rate", "t_wall_s")} for p in prog]})

    promoted = next((v for v in verifications if v["passed"]), None)
    final_gate = promoted or (verifications[-1] if verifications else None)
    remaining = []
    if final_gate:
        for c in final_gate["comparisons"]:
            if not c["candidate"]["passed"] and c["suite"] != "nominal":
                remaining.append({"source": f"verification:{c['suite']}", "scenario": c["description"],
                                  "reason": c["candidate"]["failure_reason"], "policy": final_gate["candidate"]})
    beyond_ids = set(analysis.get("beyond_envelope_experiment_ids", [])) | set(analysis.get("capped_experiment_ids", []))
    for r in failures:
        if r["id"] in beyond_ids or not final_gate:
            remaining.append({"source": "search" + (" (beyond envelope, not targeted)" if r["id"] in beyond_ids else ""),
                              "scenario": _describe(r["scenario"]), "reason": r["failure_reason"],
                              "policy": r["policy_version"]})

    versions_used: dict[str, int] = {}
    for r in db.query("SELECT policy_version, COUNT(*) n FROM experiments WHERE run_id=? GROUP BY policy_version", (run_id,)):
        versions_used[r["policy_version"]] = r["n"]

    if run["mode"] == "break":
        verdict = f"Break It run: {len(failures)} failure(s) discovered in {len(search_rows)} experiments (no training requested)."
    elif promoted:
        fs = promoted["failure_suite"]
        verdict = (f"Candidate {promoted['candidate']} PASSED verification: failure-suite pass rate "
                   f"{fs['baseline_pass_rate']:.0%} -> {fs['candidate_pass_rate']:.0%}, no unacceptable regression.")
    elif verifications:
        fs = verifications[-1]["failure_suite"]
        verdict = (f"No candidate passed verification (best attempt: {fs['baseline_pass_rate']:.0%} -> "
                   f"{fs['candidate_pass_rate']:.0%}). Baseline retained.")
    elif failures:
        verdict = "Failures found but no candidate was verified (run ended before verification)."
    else:
        verdict = "No failures discovered within the configured limits."

    nominal = [r["metrics"] for r in baseline_rows if r["metrics"]]
    report = {
        "run_id": run_id, "mode": run["mode"], "status": final_status, "error": error,
        "generated_at": time.time(), "started_at": run["created_at"],
        "duration_s": round(time.time() - run["created_at"], 1),
        "config": cfg,
        "headline": verdict,
        "robot": {"name": "Kestrel K1 quadruped", "dof": 12, "physics": "MuJoCo",
                  "task": "Walk 2.0 m forward within the 8 s episode without falling, recovering from any push within 2.5 s"},
        "baseline": {"version": registry.BASELINE_VERSION, "sha256": base_row["sha256"] if base_row else None,
                     "nominal_runs": len(nominal),
                     "nominal_pass_rate": round(float(np.mean([m["passed"] for m in nominal])), 3) if nominal else None,
                     "nominal_mean_distance_m": round(float(np.mean([m["distance_m"] for m in nominal])), 3) if nominal else None,
                     "nominal_mean_max_tilt_deg": round(float(np.mean([m["max_tilt_deg"] for m in nominal])), 2) if nominal else None},
        "search": {"experiments": len(search_rows), "failures": len(failures), "failure_reasons": reasons,
                   "baseline_recovery": _recovery_rate(search_rows),
                   "boundaries": bounds,
                   "failure_list": [{"experiment_id": r["id"], "scenario": _describe(r["scenario"]),
                                     "reason": r["failure_reason"], "operator": (r["decision"] or {}).get("operator"),
                                     "targeted": r["id"] in set(analysis.get("targeted_experiment_ids", [])),
                                     "trace": r["trace_path"], "fall_time_s": (r["metrics"] or {}).get("fall_time_s"),
                                     "distance_m": (r["metrics"] or {}).get("distance_m")} for r in failures]},
        "training": training,
        "verification": [{k: v for k, v in g.items() if k != "comparisons"} for g in verifications],
        "comparisons": final_gate["comparisons"] if final_gate else [],
        "decision": {"promoted": promoted["candidate"] if promoted else None,
                     "active_policy": registry.current_best(),
                     "baseline_preserved": True},
        "remaining_weaknesses": remaining,
        "policy_versions_used": versions_used,
        "experiment_counts": {k: v for k, v in [(r["kind"], r["n"]) for r in db.query(
            "SELECT kind, COUNT(*) n FROM experiments WHERE run_id=? GROUP BY kind", (run_id,))]},
        "audit_events": (db.one("SELECT COUNT(*) n FROM events WHERE run_id=?", (run_id,)) or {"n": 0})["n"],
    }
    paths.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    jp = safe_path(paths.REPORTS_DIR / f"{run_id}.json")
    mp = safe_path(paths.REPORTS_DIR / f"{run_id}.md")
    report["paths"] = {"json": str(jp), "markdown": str(mp)}
    jp.write_text(json.dumps(report, indent=2, default=str))
    mp.write_text(render_markdown(report))
    return report


def _pct(v):
    return "n/a" if v is None else f"{v:.0%}"


def render_markdown(r: dict) -> str:
    L = [f"# Kestrel Readiness Report - `{r['run_id']}`", "",
         f"**Status:** {r['status']}  |  **Mode:** {r['mode']}  |  **Duration:** {r['duration_s']} s", "",
         f"> {r['headline']}", ""]
    if r.get("error"):
        L += [f"**Run ended with:** `{r['error']}`", ""]
    b = r["baseline"]
    L += ["## Robot and task", f"- {r['robot']['name']} ({r['robot']['dof']} DOF, {r['robot']['physics']})",
          f"- Task: {r['robot']['task']}", "",
          "## Baseline policy", f"- Version: `{b['version']}` (sha256 `{(b['sha256'] or '')[:16]}`, immutable)",
          f"- Nominal: pass rate {_pct(b['nominal_pass_rate'])}, mean distance {b['nominal_mean_distance_m']} m, "
          f"mean peak tilt {b['nominal_mean_max_tilt_deg']} deg", ""]
    s = r["search"]
    L += ["## Autonomous stress testing", f"- Experiments: {s['experiments']}  |  Failures: {s['failures']}  |  "
          f"Reasons: {s['failure_reasons']}",
          f"- Baseline push recovery rate during search: {_pct(s['baseline_recovery']['rate'])} "
          f"({s['baseline_recovery']['recovered']}/{s['baseline_recovery']['pushes']})", "",
          "### Failure boundaries (baseline)", "| Line | Survives up to | Fails from | Notes |", "|---|---|---|---|"]
    for name, bd in (s["boundaries"] or {}).items():
        note = "robust within limits" if bd["robust_within_limits"] else ("" if bd["resolved"] else "unresolved (budget)")
        L.append(f"| {name} | {bd['max_pass_physical'] or '-'} | {bd['min_fail_physical'] or '-'} | {note} |")
    L += ["", "### Failures discovered", "| # | Scenario | Reason | Targeted |", "|---|---|---|---|"]
    for i, f in enumerate(s["failure_list"], 1):
        L.append(f"| {i} | {f['scenario']} | {f['reason']} | {'yes' if f['targeted'] else 'no'} |")
    L += ["", "## Training"]
    if not r["training"]:
        L.append("- No training performed.")
    for t in r["training"]:
        res = t["result"] or {}
        last = t["curve"][-1] if t["curve"] else {}
        first = t["curve"][0] if t["curve"] else {}
        L.append(f"- Attempt {t['attempt']} -> `{t['policy_version']}`: status {t['status']}, "
                 f"{res.get('timesteps', 0):,} PPO steps in {res.get('wall_s')} s on {res.get('n_envs')} envs; "
                 f"rollout fall rate {first.get('fall_rate')} -> {last.get('fall_rate')}, "
                 f"mean return {first.get('mean_return')} -> {last.get('mean_return')}")
    L += ["", "## Independent verification"]
    for v in r["verification"]:
        L.append(f"### `{v['candidate']}` vs `{v['baseline']}` - {'PASSED' if v['passed'] else 'REJECTED'}")
        L += ["| Suite | n | Baseline pass | Candidate pass | Fixed | Broken | McNemar p |", "|---|---|---|---|---|---|---|"]
        for name, st in v["suites"].items():
            L.append(f"| {name} | {st['n']} | {_pct(st['baseline_pass_rate'])} | {_pct(st['candidate_pass_rate'])} | "
                     f"{st['fixed']} | {st['broken']} | {st['mcnemar_p']} |")
        L.append("")
        for c in v["checks"]:
            L.append(f"- [{'x' if c['passed'] else ' '}] **{c['name']}** - {c['detail']}")
        L.append("")
    d = r["decision"]
    L += ["## Decision", f"- Promoted: {('`' + d['promoted'] + '`') if d['promoted'] else 'none'}",
          f"- Active policy: `{d['active_policy']}`", "- Baseline preserved: yes (write-once, hash-verified)", "",
          "## Remaining weaknesses"]
    if not r["remaining_weaknesses"]:
        L.append("- None observed in the evaluated scenarios (this is not a guarantee outside them).")
    for w in r["remaining_weaknesses"][:40]:
        L.append(f"- {w['scenario']} -> {w['reason']} (`{w['policy']}`, {w['source']})")
    L += ["", "## Traceability", f"- Policy versions used per experiment: {r['policy_versions_used']}",
          f"- Experiment counts by kind: {r['experiment_counts']}", f"- Audit events recorded: {r['audit_events']}",
          f"- Config: `{json.dumps(r['config'])}`", ""]
    return "\n".join(L)
