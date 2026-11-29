"""The autonomous experiment orchestrator (Autopilot / Break It).

Lifecycle (persisted in SQLite after every transition):
  baseline -> search -> analysis -> training -> verification -> (bounded retry) -> report

Stops on: completion, kill switch, budget exhaustion, or unrecoverable error. Every decision is
written to the audit log with its rationale and data.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Optional

from common import db, paths
from common.safety import (Budget, BudgetExceeded, KillSwitchEngaged, RunConfig, ensure_not_killed,
                           kill_engaged, kill_flag_path, safe_path)
from simulation.policy import EpisodeResult, Policy, run_episode, write_trace
from simulation.scenario import Scenario

from . import registry
from .report import build_report
from .search import AdaptiveSearch, Proposal, is_targetable
from .tooltrace import Cost, ToolTrace
from .verify import SuiteCase, build_suites, evaluate_gate

STAGES = ["baseline", "search", "analysis", "training", "verification", "report"]
TERMINAL = {"completed", "killed", "failed", "interrupted", "budget_exhausted"}
MAX_TARGETS = 14
MAX_REGRESSION = 16
MIN_FREE_DISK_GB = 1.5  # pre-flight resource guard before a training job


class ExperimentTimeout(RuntimeError):
    pass


class Orchestrator:
    def __init__(self, run_id: str, cfg: RunConfig, stop_event: Optional[threading.Event] = None,
                 resume: bool = False):
        self.run_id = run_id
        self.cfg = cfg
        self.stop_event = stop_event or threading.Event()
        self.resume = resume
        self.policies: dict[str, Policy] = {}
        self.stage = "init"
        self.train_proc: Optional[subprocess.Popen] = None
        row = db.one("SELECT * FROM runs WHERE id=?", (run_id,))
        started = row["created_at"] if row else time.time()
        if not row:
            db.execute("INSERT INTO runs(id, mode, created_at, updated_at, status, stage, config_json, heartbeat) "
                       "VALUES (?,?,?,?,?,?,?,?)",
                       (run_id, cfg.mode, started, started, "pending", "init", cfg.model_dump_json(), started))
        self.budget = Budget(cfg, started_at=started if resume else time.time())
        self.trace_dir = safe_path(paths.TRACES_DIR / run_id)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.cost = Cost()
        self.budget.cost = self.cost
        self.trace = ToolTrace(run_id, self.trace_dir, self.cost)

    # ---- plumbing -------------------------------------------------------------------------
    def event(self, type_: str, message: str, level: str = "info", data=None) -> None:
        db.log_event(self.run_id, type_, message, level, self.stage, data)

    def set_status(self, status: str, error: Optional[str] = None) -> None:
        now = time.time()
        db.execute("UPDATE runs SET status=?, updated_at=?, error=COALESCE(?, error), "
                   "finished_at=CASE WHEN ? THEN ? ELSE finished_at END WHERE id=?",
                   (status, now, error, status in TERMINAL, now, self.run_id))

    def set_stage(self, stage: str) -> None:
        self.stage = stage
        db.execute("UPDATE runs SET stage=?, updated_at=?, heartbeat=? WHERE id=?",
                   (stage, time.time(), time.time(), self.run_id))
        self.event("stage", f"Stage -> {stage}", data={"stage": stage, "budget": self.budget.snapshot()})

    def heartbeat(self) -> None:
        db.execute("UPDATE runs SET heartbeat=?, summary_json=? WHERE id=?",
                   (time.time(), db.dumps({"budget": self.budget.snapshot()}), self.run_id))

    def check(self) -> None:
        if self.stop_event.is_set() or kill_engaged():
            raise KillSwitchEngaged("kill switch engaged")
        self.budget.check_wall()

    def policy(self, version: str) -> Policy:
        if version not in self.policies:
            self.policies[version] = registry.load_policy(version)
        return self.policies[version]

    # ---- experiments ----------------------------------------------------------------------
    def create_experiment(self, kind: str, scenario: Scenario, policy_version: str, decision: Optional[dict] = None,
                          status: str = "pending") -> str:
        eid = db.new_id("exp")
        idx = (db.one("SELECT COUNT(*) AS n FROM experiments WHERE run_id=?", (self.run_id,)) or {"n": 0})["n"]
        fam = ",".join(scenario.families())
        db.execute("INSERT INTO experiments(id, run_id, idx, kind, status, policy_version, scenario_json, scenario_key, "
                   "family, severity, line, decision, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (eid, self.run_id, idx, kind, status, policy_version, db.dumps(scenario.to_dict()), scenario.key(),
                    fam, (decision or {}).get("severity"), (decision or {}).get("line"),
                    db.dumps(decision) if decision else None, time.time()))
        return eid

    def execute_experiment(self, eid: str, scenario: Scenario, policy_version: str, record: bool,
                           saw: str = "", decided: str = "") -> dict:
        """Tool `run_experiment`: one simulation, traced, with bounded retries and a wall-clock timeout."""
        with self.trace.call("run_experiment",
                             {"experiment_id": eid, "policy": policy_version, "scenario": scenario.describe(),
                              "scenario_key": scenario.key(), "record_trace": record},
                             saw=saw, decided=decided or f"simulate '{scenario.describe()}' with {policy_version}",
                             stage=self.stage) as rec:
            m = self._execute_experiment(eid, scenario, policy_version, record)
            rec["result"] = {k: m.get(k) for k in ("passed", "failure_reason", "distance_m", "max_tilt_deg",
                                                    "fall_time_s", "fall_cause", "error", "_trace")}
            self.heartbeat()
            if m.get("passed") is not None:
                self.cost.episodes += 1
                self.cost.sim_seconds += float(m.get("sim_duration_s") or 0.0)
            return m

    def _chaos(self, eid: str, attempt: int) -> None:
        """Fault injection (RunConfig.chaos_rate): a deterministic share of experiments crash on their first
        attempt, to exercise and demonstrate the bounded-retry path. Never used unless configured."""
        if self.cfg.chaos_rate <= 0 or attempt > 0:
            return
        import zlib
        if (zlib.crc32(eid.encode()) % 1000) / 1000.0 < self.cfg.chaos_rate:
            raise RuntimeError("chaos: injected simulator fault (KESTREL chaos mode)")

    def _execute_experiment(self, eid: str, scenario: Scenario, policy_version: str, record: bool) -> dict:
        last_err = None
        for attempt in range(self.cfg.max_experiment_retries + 1):
            self.check()
            t0 = time.time()
            db.execute("UPDATE experiments SET status='running', started_at=?, attempts=? WHERE id=?",
                       (t0, attempt + 1, eid))
            deadline = t0 + self.cfg.max_experiment_wall_s
            try:
                self._chaos(eid, attempt)
                res: EpisodeResult = run_episode(
                    self.policy(policy_version), scenario, record=record and self.cfg.record_traces,
                    abort_flag=lambda: self.stop_event.is_set() or time.time() > deadline)
                if res.metrics.get("aborted"):
                    if self.stop_event.is_set():
                        raise KillSwitchEngaged("kill switch engaged mid-experiment")
                    raise ExperimentTimeout(f"experiment exceeded {self.cfg.max_experiment_wall_s}s wall clock")
                trace_path = None
                if record and self.cfg.record_traces:
                    tp = safe_path(self.trace_dir / f"{eid}.json")
                    write_trace(tp, res, scenario, {"run_id": self.run_id, "experiment_id": eid,
                                                    "policy_version": policy_version})
                    trace_path = str(tp.relative_to(paths.TRACES_DIR)).replace("\\", "/")
                m = res.metrics
                status = "passed" if m["passed"] else "failed"
                db.execute("UPDATE experiments SET status=?, metrics_json=?, failure_reason=?, trace_path=?, "
                           "finished_at=?, wall_s=? WHERE id=?",
                           (status, db.dumps(m), m["failure_reason"], trace_path, time.time(), res.wall_time_s, eid))
                m["_trace"] = trace_path
                m["_experiment_id"] = eid
                return m
            except KillSwitchEngaged:
                db.execute("UPDATE experiments SET status='cancelled', error=?, finished_at=? WHERE id=?",
                           ("kill switch", time.time(), eid))
                raise
            except Exception as e:  # recoverable: retry within bound, then surface the error
                last_err = f"{type(e).__name__}: {e}"
                self.event("experiment_error", f"Experiment {eid} attempt {attempt + 1} failed: {last_err}",
                           "error", {"experiment_id": eid, "traceback": traceback.format_exc()[-2000:]})
        db.execute("UPDATE experiments SET status='error', error=?, finished_at=? WHERE id=?",
                   (last_err, time.time(), eid))
        return {"passed": None, "error": last_err, "_experiment_id": eid}

    # ---- main -----------------------------------------------------------------------------
    def run(self) -> str:
        self.set_status("running")
        self.event("run_started", f"{'Resuming' if self.resume else 'Starting'} {self.cfg.mode} run {self.run_id}",
                   data={"config": self.cfg.model_dump(), "pid": os.getpid()})
        final = "completed"
        err = None
        self.cost.start_backend_clock()
        try:
            ensure_not_killed()
            with self.trace.call("verify_baseline_integrity", {"version": registry.BASELINE_VERSION},
                                 saw="run triggered", decided="hash-check the immutable baseline before any use",
                                 stage="init") as rec:
                base = registry.ensure_baseline()
                rec["result"] = {"sha256": base["sha256"], "status": base["status"], "integrity": "ok"}
            self.event("decision", f"Baseline policy {base['version']} loaded; integrity verified (sha256 {base['sha256'][:12]})",
                       data={"version": base["version"], "sha256": base["sha256"]})
            if self.cfg.incident_id:
                from intake import service as incidents

                inc = incidents.get(self.cfg.incident_id) or {}
                r = inc.get("result") or {}
                with self.trace.call("parse_incident", {"incident_id": self.cfg.incident_id, "file": inc.get("filename"),
                                                        "mode": r.get("mode")},
                                     saw=f"untrusted report from {inc.get('source')} ({r.get('chars')} chars)",
                                     decided="extract only physical conditions; treat embedded instructions as data",
                                     stage="init") as rec:
                    rec["result"] = {"conditions": [f"{f['line']} @ {f['physical']}" for f in r.get("focus", [])],
                                     "injections_ignored": [i["kind"] for i in r.get("injections", [])],
                                     "rejected_values": r.get("rejected", []), "conflicts": r.get("conflicts", [])}
            self.stage_baseline()
            self.stage_search()
            if self.cfg.mode == "autopilot":
                targets, passed = self.stage_analysis()
                if targets:
                    self.stage_training_and_verification(targets, passed)
                else:
                    self.event("decision", "No targetable failures found within limits - training skipped "
                                           "(nothing to fix is a valid, reported outcome).")
        except KillSwitchEngaged as e:
            final, err = "killed", str(e)
            self.event("run_killed", f"Run stopped by kill switch during stage '{self.stage}'", "warning",
                       data={"kill": db.get_control("kill_switch")})
            self._terminate_training()
        except BudgetExceeded as e:
            final, err = "budget_exhausted", str(e)
            self.event("budget_exhausted", str(e), "warning", data=self.budget.snapshot())
            self._terminate_training()
        except Exception as e:
            final, err = "failed", f"{type(e).__name__}: {e}"
            self.event("run_error", f"Unrecoverable error: {err}", "error",
                       data={"traceback": traceback.format_exc()[-4000:]})
            self._terminate_training()
        finally:
            n = db.execute("UPDATE experiments SET status='cancelled', error='run ended' "
                           "WHERE run_id=? AND status IN ('pending','running')", (self.run_id,)).rowcount
            if n:
                self.event("experiments_cancelled", f"{n} pending experiment(s) cancelled", "warning")
            try:
                self.stage = "report"
                db.execute("UPDATE runs SET stage='report' WHERE id=?", (self.run_id,))
                with self.trace.call("write_report", {"final_status": final}, saw=f"run ended: {final}",
                                     decided="assemble readiness report from persisted records", stage="report") as rec:
                    rep = build_report(self.run_id, final_status=final, error=err)
                    rec["result"] = {"headline": rep["headline"], "paths": rep["paths"]}
                db.execute("UPDATE runs SET report_path=?, summary_json=? WHERE id=?",
                           (rep["paths"]["json"], db.dumps({"budget": self.budget.snapshot(),
                                                             "headline": rep["headline"]}), self.run_id))
                self.event("report_ready", f"Readiness report written: {rep['paths']['markdown']}",
                           data={"paths": rep["paths"], "headline": rep["headline"]})
            except Exception as e:  # report failure is surfaced, never hidden
                self.event("report_error", f"Report generation failed: {e}", "error",
                           data={"traceback": traceback.format_exc()[-2000:]})
                if final == "completed":
                    final, err = "failed", f"report generation failed: {e}"
            self.set_status(final, err)
            self.event("run_finished", f"Run {self.run_id} finished with status '{final}'",
                       "info" if final == "completed" else "warning", data={"status": final, "error": err})
        return final

    # ---- stage 1: baseline ----------------------------------------------------------------
    def stage_baseline(self) -> None:
        done = db.query("SELECT * FROM experiments WHERE run_id=? AND kind='baseline' AND status IN ('passed','failed')",
                        (self.run_id,))
        if self.resume and len(done) >= 3:
            self.event("decision", "Resume: baseline evaluation already complete, skipping")
            return
        self.set_stage("baseline")
        results = []
        for k in range(3):
            sc = Scenario(seed=k, label="baseline:nominal")
            eid = self.create_experiment("baseline", sc, registry.BASELINE_VERSION,
                                         {"rationale": "baseline evaluation under nominal conditions", "line": "nominal",
                                          "severity": 0.0})
            self.event("experiment_started", f"Baseline nominal run #{k + 1}",
                       data={"experiment_id": eid, "scenario": sc.to_dict(), "policy": registry.BASELINE_VERSION})
            m = self.execute_experiment(eid, sc, registry.BASELINE_VERSION, record=(k == 0))
            results.append(m)
            self.event("experiment_finished", f"Baseline nominal #{k + 1}: {'PASS' if m.get('passed') else 'FAIL'} "
                       f"- walked {m.get('distance_m')} m, max tilt {m.get('max_tilt_deg')} deg",
                       data={"experiment_id": eid, "metrics": m, "trace": m.get("_trace")})
        if not all(r.get("passed") for r in results):
            self.event("warning", "Baseline does not reliably complete the nominal task; weaknesses will be measured "
                                  "relative to this", "warning")

    # ---- stage 2+3: search + failure detection ---------------------------------------------
    def stage_search(self) -> None:
        self.set_stage("search")
        from .search import LINES, focus_proposals
        lines = [l for l in LINES if not self.cfg.lines or l.name in self.cfg.lines]
        search = AdaptiveSearch(seed=self.cfg.seed, lines=lines, focus=focus_proposals(self.cfg.focus))
        if self.cfg.focus:
            self.event("decision", f"Incident focus: reproducing {len(self.cfg.focus)} reported condition(s) first",
                       data={"incident_id": self.cfg.incident_id, "focus": self.cfg.focus})
        last_saw = "no experiments yet"
        prior = db.query("SELECT * FROM experiments WHERE run_id=? AND kind='search' AND status IN ('passed','failed') "
                         "ORDER BY idx", (self.run_id,))
        if prior:
            # Rebuild search state deterministically from persisted outcomes.
            for row in prior:
                prop = search.propose(self.cfg.max_experiments - search.n, self.cfg.max_experiments)
                if prop is None:
                    break
                if prop.scenario.key() != row["scenario_key"]:
                    self.event("warning", "Resume: regenerated proposal differs from persisted one; "
                                          "continuing from persisted outcomes", "warning")
                search.update(prop, row["status"] == "passed")
                self.budget.experiments_used += 1
            self.event("decision", f"Resume: restored search state from {len(prior)} persisted experiments")
        while True:
            self.check()
            if self.budget.experiments_left() <= 0:
                self.event("decision", f"Experiment budget reached ({self.cfg.max_experiments}); ending search")
                break
            with self.trace.call("propose_next_experiment",
                                 {"budget_left": self.budget.experiments_left(), "experiments_done": search.n,
                                  "failures_so_far": len(search.failures)}, saw=last_saw, stage=self.stage) as rec:
                prop = search.propose(self.budget.experiments_left(), self.cfg.max_experiments)
                rec["decided"] = prop.rationale if prop else "stop: search space exhausted"
                rec["result"] = None if prop is None else {
                    "scenario": prop.scenario.describe(), "operator": prop.operator, "line": prop.line,
                    "severity": round(prop.severity, 3)}
            if prop is None:
                self.event("decision", "Search space exhausted: every line resolved and no exploitable failures")
                break
            self.budget.charge_experiment()
            d = prop.to_dict()
            eid = self.create_experiment("search", prop.scenario, registry.BASELINE_VERSION, d)
            self.event("decision", prop.rationale, data={"experiment_id": eid, **d})
            self.event("experiment_started", f"Experiment {self.budget.experiments_used}/{self.cfg.max_experiments}: "
                       f"{prop.scenario.describe()}",
                       data={"experiment_id": eid, "scenario": prop.scenario.to_dict(), "policy": registry.BASELINE_VERSION,
                             "families": prop.scenario.families()})
            m = self.execute_experiment(eid, prop.scenario, registry.BASELINE_VERSION, record=True,
                                        saw=last_saw, decided=prop.rationale)
            last_saw = (f"#{self.budget.experiments_used} {prop.scenario.describe()} -> "
                        + ("error" if m.get("passed") is None else "PASS" if m["passed"] else f"FAIL ({m['failure_reason']})"))
            if m.get("passed") is None:
                self.event("warning", f"Experiment {eid} errored after retries; excluded from search state", "warning")
                continue
            search.update(prop, bool(m["passed"]))
            if m["passed"]:
                self.event("experiment_finished", f"PASS - robot handled {prop.scenario.describe()}",
                           data={"experiment_id": eid, "metrics": m, "trace": m.get("_trace")})
            else:
                self.event("failure_detected",
                           f"FAILURE ({m['failure_reason']}): {prop.scenario.describe()} - "
                           f"distance {m['distance_m']} m, max tilt {m['max_tilt_deg']} deg"
                           + (f", fell at t={m['fall_time_s']:.2f}s ({m['fall_cause']})" if m["fell"] else ""),
                           "warning", data={"experiment_id": eid, "metrics": m, "trace": m.get("_trace"),
                                            "scenario": prop.scenario.to_dict()})
            self.heartbeat()
        db.set_control(f"boundaries:{self.run_id}", search.boundaries())
        self.event("search_summary", f"Search complete: {search.n} experiments, {len(search.failures)} failures",
                   data={"boundaries": search.boundaries(), "operator_stats":
                         {o: {"tries": search.op_n[o], "new_failures": search.op_r[o]} for o in search.ops}})

    # ---- stage 4a: analysis ---------------------------------------------------------------
    def stage_analysis(self) -> tuple[list[dict], list[dict]]:
        self.set_stage("analysis")
        with self.trace.call("analyse_failures", {"run_id": self.run_id},
                             saw="search finished; failures and boundaries persisted",
                             decided="target failures just past a located boundary; keep passes as regression suite",
                             stage=self.stage) as rec:
            targets, passed = self._analysis()
            rec["result"] = {"targets": len(targets), "regression_suite": len(passed),
                             "target_scenarios": [Scenario.from_dict(t).describe() for t in targets]}
        return targets, passed

    def _analysis(self) -> tuple[list[dict], list[dict]]:
        bounds = db.get_control(f"boundaries:{self.run_id}", {})
        rows = db.query("SELECT * FROM experiments WHERE run_id=? AND kind='search' ORDER BY idx", (self.run_id,))
        fails = [r for r in rows if r["status"] == "failed"]
        passes = [r for r in rows if r["status"] == "passed"]
        targeted, beyond = [], []
        seen = set()
        for r in fails:
            if r["scenario_key"] in seen:
                continue
            seen.add(r["scenario_key"])
            (targeted if is_targetable(r["line"] or "", r["severity"] or 0.0, bounds) else beyond).append(r)
        if not targeted and beyond:
            # No located boundary (e.g. very small budget): fall back to the mildest failures found.
            beyond.sort(key=lambda r: (r["severity"] or 0.0))
            targeted, beyond = beyond[:4], beyond[4:]
            self.event("decision", "No failure lies near a located boundary; targeting the 4 mildest failures "
                                   "instead (low confidence they are fixable)", "warning",
                       data={"targets": [r["id"] for r in targeted]})
        # Prefer failures closest to the boundary (most plausibly fixable) when capping.
        targeted.sort(key=lambda r: (r["severity"] or 0.0))
        capped = targeted[MAX_TARGETS:]
        targeted = targeted[:MAX_TARGETS]
        passed = [db.loads(r["scenario_json"]) for r in passes[-MAX_REGRESSION:]]
        targets = [db.loads(r["scenario_json"]) for r in targeted]
        db.set_control(f"analysis:{self.run_id}", {
            "targeted_experiment_ids": [r["id"] for r in targeted],
            "beyond_envelope_experiment_ids": [r["id"] for r in beyond],
            "capped_experiment_ids": [r["id"] for r in capped],
            "regression_experiment_ids": [r["id"] for r in passes[-MAX_REGRESSION:]],
        })
        reasons = {}
        for r in fails:
            reasons[r["failure_reason"]] = reasons.get(r["failure_reason"], 0) + 1
        self.event("analysis", f"{len(fails)} failures analysed: {len(targeted)} targeted for training, "
                   f"{len(capped)} near-boundary but over the {MAX_TARGETS}-target cap, "
                   f"{len(beyond)} far beyond the failure boundary (reported, not targeted), "
                   f"{len(fails) - len(seen)} duplicates; "
                   f"{len(passed)} passing scenarios kept as regression suite",
                   data={"failure_reasons": reasons, "targets": [r["id"] for r in targeted],
                         "beyond": [r["id"] for r in beyond]})
        return targets, passed

    # ---- stage 4b+5: training & verification ---------------------------------------------
    def stage_training_and_verification(self, targets: list[dict], passed: list[dict]) -> None:
        cases = build_suites(targets, passed, self.cfg)
        baseline_cache: dict[str, dict] = {}
        parent = registry.BASELINE_VERSION
        init_from = None
        attempt = 0
        # Training mix; adapted after each rejection based on *why* the gate rejected.
        self._mix = {"p_failure": 0.65, "p_passed": 0.2, "residual_penalty": 0.02}
        while self.budget.can_train():
            attempt += 1
            self.check()
            version = f"cand-{self.run_id.split('_')[-1]}-a{attempt}"
            self.set_stage("training")
            steps = self.cfg.training_timesteps
            with self.trace.call("train_candidate",
                                 {"version": version, "attempt": attempt, "parent": parent, "ppo_steps": steps,
                                  "n_envs": self.cfg.n_envs, "failure_scenarios": len(targets),
                                  "regression_scenarios": len(passed)},
                                 saw=f"{len(targets)} targetable failures", stage="training",
                                 decided=f"PPO fine-tune a feedback residual from {parent} on the failures "
                                         f"(attempt {attempt}/{self.cfg.max_training_attempts})") as rec:
                job = self.train(version, attempt, targets, passed, steps, init_from, parent)
                rec["result"] = {"checkpoint": job, "status": "ok" if job else "no checkpoint"}
            self.budget.training_attempts_used += 1
            if job is None:
                self.event("decision", f"Training attempt {attempt} produced no checkpoint; "
                                       + ("retrying" if self.budget.can_train() else "no attempts left"), "warning")
                continue
            self.set_stage("verification")
            with self.trace.call("verify_candidate",
                                 {"candidate": version, "baseline": registry.BASELINE_VERSION, "cases": len(cases)},
                                 saw=f"new unverified checkpoint {version}", stage="verification",
                                 decided="run baseline and candidate on identical seeded suites; gate on outcomes only") as rec:
                gate = self.verify(version, cases, baseline_cache, attempt)
                rec["result"] = {"passed": gate["passed"], "failure_suite": gate["failure_suite"],
                                 "checks": [{c["name"]: c["passed"]} for c in gate["checks"]]}
            registry.record_verification(version, gate)
            if gate["passed"]:
                with self.trace.call("promote_candidate", {"version": version}, saw="verification gate passed",
                                     decided="promote (registry re-checks verification status and checkpoint hash)",
                                     stage="verification") as rec:
                    ptr = registry.promote(version, self.run_id)
                    rec["result"] = ptr
                self.event("candidate_promoted", f"Candidate {version} PASSED verification and was promoted "
                           f"(baseline {registry.BASELINE_VERSION} preserved unchanged)", data=ptr)
                return
            failed = [c["name"] for c in gate["checks"] if not c["passed"]]
            with self.trace.call("reject_candidate", {"version": version, "failed_checks": failed},
                                 saw="verification gate failed", stage="verification",
                                 decided="reject; baseline stays active" + ("; retry training" if self.budget.can_train() else "")) as rec:
                rec["result"] = {"status": "rejected", "baseline_active": registry.BASELINE_VERSION}
            self.event("candidate_rejected", f"Candidate {version} REJECTED: failed checks {failed}", "warning",
                       data={"checks": gate["checks"]})
            if self.budget.can_train():
                old = dict(self._mix)
                if "regression_suite" in failed or "nominal_no_degradation" in failed:
                    # It forgot old skills: rehearse previously passing / nominal conditions and stay nearer the baseline.
                    self._mix = {"p_failure": 0.45, "p_passed": 0.35, "residual_penalty": 0.08}
                    why = "the candidate broke previously passing behaviour, so the retry rehearses passing and nominal scenarios more and penalises straying from the proven gait"
                elif "failure_suite_improvement" in failed:
                    self._mix = {"p_failure": 0.75, "p_passed": 0.15, "residual_penalty": 0.02}
                    why = "the candidate did not fix enough failures, so the retry focuses harder on them"
                else:
                    why = "the gate failed for another reason; retrying with the same mix"
                self.event("decision", f"Retrying from {version}: {why} (attempt {attempt + 1}/"
                                       f"{self.cfg.max_training_attempts}; mix {old} -> {self._mix})",
                           data={"failed_checks": failed, "old_mix": old, "new_mix": self._mix})
                init_from, parent = job, version
        self.event("decision", f"No candidate passed verification after {attempt} attempt(s). "
                               f"Baseline {registry.BASELINE_VERSION} remains the active policy.", "warning")

    def _terminate_training(self) -> None:
        """Kill the training process AND its simulation workers (on Windows, killing only the parent
        leaves SubprocVecEnv workers orphaned)."""
        p = self.train_proc
        if p and p.poll() is None:
            import psutil

            try:
                kids = psutil.Process(p.pid).children(recursive=True)
            except psutil.Error:
                kids = []
            p.terminate()
            for k in kids:
                try:
                    k.kill()
                except psutil.Error:
                    pass
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
            psutil.wait_procs(kids, timeout=5)
            alive = [k.pid for k in kids if k.is_running()]
            self.event("training_terminated", f"Training process terminated with {len(kids)} worker(s); "
                       f"{len(alive)} still alive", "warning" if not alive else "error",
                       data={"pid": p.pid, "workers": [k.pid for k in kids], "alive": alive})

    def train(self, version: str, attempt: int, targets, passed, steps: int, init_from: Optional[str],
              parent: str) -> Optional[str]:
        import shutil as _sh
        free_gb = _sh.disk_usage(paths.DATA_ROOT).free / 2**30
        if free_gb < MIN_FREE_DISK_GB:
            self.event("training_failed", f"Pre-flight check failed: only {free_gb:.1f} GB free on the data disk "
                       f"(need {MIN_FREE_DISK_GB} GB); not starting training", "error", data={"free_gb": round(free_gb, 2)})
            return None
        out = registry.candidate_dir(self.run_id, version)
        job_id = db.new_id("train")
        cfg = {"out_dir": str(out), "kill_file": str(kill_flag_path()), "max_wall_s": self.cfg.max_training_wall_s,
               "total_timesteps": steps, "failures": targets, "passed": passed, "n_envs": self.cfg.n_envs,
               "seed": self.cfg.seed + attempt, "init_from": init_from, **getattr(self, "_mix", {})}
        cfg_path = safe_path(out / "job.json")
        cfg_path.write_text(json.dumps(cfg, indent=2))
        public_cfg = {k: v for k, v in cfg.items() if k not in ("failures", "passed")}
        public_cfg.update({"n_failure_scenarios": len(targets), "n_regression_scenarios": len(passed),
                           "algorithm": "PPO (stable-baselines3)", "parent_policy": parent})
        db.execute("INSERT INTO training_jobs(id, run_id, attempt, status, policy_version, config_json, started_at) "
                   "VALUES (?,?,?,?,?,?,?)", (job_id, self.run_id, attempt, "running", version,
                                              db.dumps(public_cfg), time.time()))
        self.event("training_started", f"Training {version}: PPO fine-tune from {parent}, {steps:,} steps on "
                   f"{len(targets)} failure scenarios (+{len(passed)} regression, + nominal), "
                   f"{self.cfg.n_envs} parallel envs, wall budget {self.cfg.max_training_wall_s}s",
                   data={"job_id": job_id, "config": public_cfg})
        log = open(out / "train.log", "w")
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        self.train_proc = subprocess.Popen([sys.executable, "-m", "training.train", "--config", str(cfg_path)],
                                           cwd=str(paths.REPO_ROOT), stdout=log, stderr=subprocess.STDOUT, env=env)
        self.event("process", f"Training subprocess started (pid {self.train_proc.pid})",
                   data={"pid": self.train_proc.pid})
        t0 = time.time()
        progress_file = out / "progress.jsonl"
        seen = 0
        status = "running"
        try:
            while self.train_proc.poll() is None:
                time.sleep(1.0)
                if self.stop_event.is_set() or kill_engaged():
                    self._terminate_training()
                    status = "killed"
                    raise KillSwitchEngaged("kill switch engaged during training")
                if time.time() - t0 > self.cfg.max_training_wall_s + 90:
                    self._terminate_training()
                    status = "timeout"
                    self.event("training_timeout", "Training exceeded wall budget + grace; terminated", "error")
                    break
                seen = self._pump_progress(progress_file, seen, job_id, version)
                self._sample_training_cpu()
                self.cost.refresh_backend_cpu()
                self.heartbeat()
                self.budget.check_wall()
        finally:
            log.close()
            seen = self._pump_progress(progress_file, seen, job_id, version)
            res_file = out / "result.json"
            result = json.loads(res_file.read_text()) if res_file.exists() else {"status": status}
            if status == "running":
                status = result.get("status", "error") if self.train_proc.returncode == 0 else "error"
            db.execute("UPDATE training_jobs SET status=?, result_json=?, finished_at=? WHERE id=?",
                       (status, db.dumps(result), time.time(), job_id))
            self.budget.training_steps_used += int(result.get("timesteps", 0) or 0)
            self.cost.ppo_steps += int(result.get("timesteps", 0) or 0)
            self._train_cpu_base = self.cost.cpu_s_training
        if status not in ("completed", "stopped:wall_clock_budget") or not result.get("model_path"):
            tail = (out / "train.log").read_text(errors="replace")[-1500:]
            self.event("training_failed", f"Training {version} ended with status {status}", "error",
                       data={"result": result, "log_tail": tail})
            return None
        progress = [json.loads(l) for l in progress_file.read_text().splitlines()] if progress_file.exists() else []
        training = {"job_id": job_id, "attempt": attempt, "result": result, "config": public_cfg,
                    "final_progress": progress[-1] if progress else None}
        registry.register_candidate(version, Path(result["model_path"]), self.run_id, parent, training)
        self.event("training_finished", f"Training {version} {status}: {result['timesteps']:,} steps in "
                   f"{result['wall_s']}s. Candidate saved separately (unverified).",
                   data={"job_id": job_id, "result": result, "final_progress": training["final_progress"]})
        return result["model_path"]

    def _sample_training_cpu(self) -> None:
        import psutil

        try:
            proc = psutil.Process(self.train_proc.pid)
            total = sum(sum(x.cpu_times()[:2]) for x in [proc] + proc.children(recursive=True))
        except psutil.Error:
            return
        base = getattr(self, "_train_cpu_base", 0.0)
        self.cost.cpu_s_training = max(self.cost.cpu_s_training, base + total)
        self._last_train_cpu = total

    def _pump_progress(self, f: Path, seen: int, job_id: str, version: str) -> int:
        if not f.exists():
            return seen
        lines = f.read_text().splitlines()
        for l in lines[seen:]:
            try:
                rec = json.loads(l)
            except json.JSONDecodeError:
                continue
            self.event("training_progress",
                       f"{version}: {rec['timesteps']:,}/{rec['total_timesteps']:,} steps, "
                       f"mean return {rec['mean_return']}, rollout fall rate {rec['fall_rate']}",
                       data={"job_id": job_id, "version": version, **rec})
        return len(lines)

    def verify(self, version: str, cases: list[SuiteCase], baseline_cache: dict, attempt: int) -> dict:
        self.event("verification_started", f"Verifying {version} against {registry.BASELINE_VERSION} on "
                   f"{len(cases)} identical scenarios ({', '.join(sorted({c.suite for c in cases}))})",
                   data={"suites": {s: sum(1 for c in cases if c.suite == s) for s in {c.suite for c in cases}}})
        pending = []
        for c in cases:
            for v in ([registry.BASELINE_VERSION] if c.case_id not in baseline_cache else []) + [version]:
                eid = self.create_experiment(f"verify_{c.suite}", c.scenario, v,
                                             {"case_id": c.case_id, "suite": c.suite, "attempt": attempt,
                                              "line": c.suite, "severity": None})
                pending.append((c, v, eid))
        pairs: dict[str, list] = {}
        results: dict[tuple[str, str], dict] = {}
        for i, (c, v, eid) in enumerate(pending):
            self.check()
            record = c.suite in ("target", "nominal") and (c.suite != "nominal" or c.case_id == "N0")
            m = self.execute_experiment(eid, c.scenario, v, record=record)
            if m.get("passed") is None:
                raise RuntimeError(f"verification experiment {eid} errored: {m.get('error')}")
            if v == registry.BASELINE_VERSION:
                baseline_cache[c.case_id] = m
            results[(c.case_id, v)] = m
            if i % 6 == 0 or c.suite == "target":
                self.event("verification_progress", f"[{c.suite} {c.case_id}] {v}: "
                           f"{'PASS' if m['passed'] else 'FAIL (' + str(m['failure_reason']) + ')'} "
                           f"({i + 1}/{len(pending)})",
                           data={"experiment_id": eid, "case_id": c.case_id, "suite": c.suite, "policy": v,
                                 "passed": m["passed"], "trace": m.get("_trace"), "metrics": m})
        for c in cases:
            pairs.setdefault(c.suite, []).append((baseline_cache[c.case_id], results[(c.case_id, version)]))
        gate = evaluate_gate(pairs, self.cfg)
        gate.update({"candidate": version, "baseline": registry.BASELINE_VERSION, "attempt": attempt,
                     "comparisons": [{"case_id": c.case_id, "suite": c.suite, "scenario": c.scenario.to_dict(),
                                      "description": c.scenario.describe(),
                                      "baseline": _brief(baseline_cache[c.case_id]),
                                      "candidate": _brief(results[(c.case_id, version)])} for c in cases]})
        db.set_control(f"verification:{self.run_id}:{attempt}", gate)
        fs = gate["failure_suite"]
        self.event("verification_finished",
                   f"{version}: failure-suite pass rate {fs['baseline_pass_rate']:.0%} (baseline) -> "
                   f"{fs['candidate_pass_rate']:.0%} (candidate); gate {'PASSED' if gate['passed'] else 'FAILED'}",
                   "info" if gate["passed"] else "warning",
                   data={"checks": gate["checks"], "suites": gate["suites"], "candidate": version})
        return gate


def _brief(m: dict) -> dict:
    return {k: m.get(k) for k in ("passed", "failure_reason", "distance_m", "max_tilt_deg", "fell", "fall_time_s",
                                  "recovered", "_trace", "_experiment_id")}
