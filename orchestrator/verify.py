"""Independent verification gate.

Both the immutable baseline and the candidate are run, with deterministic seeds, on:
  * target     - the exact failure scenarios that training targeted
  * variants   - the same failure conditions with fresh initial-state seeds (unseen during training)
  * nominal    - normal operating conditions
  * regression - scenarios the baseline passed during search
  * holdout    - freshly sampled jittered scenarios (reported, not gated)

The gate is computed only from these simulation outcomes - never from training reward.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import Callable

import numpy as np

from common.safety import RunConfig
from simulation.scenario import Scenario
from training.scenario_pool import ScenarioPool


@dataclass
class SuiteCase:
    suite: str
    scenario: Scenario
    case_id: str


def build_suites(targets: list[dict], passed: list[dict], cfg: RunConfig) -> list[SuiteCase]:
    cases: list[SuiteCase] = []
    for i, d in enumerate(targets):
        sc = Scenario.from_dict(d)
        sc.label = "verify:target"
        cases.append(SuiteCase("target", sc, f"T{i}"))
        for k in range(cfg.verification_seeds):
            v = copy.deepcopy(sc)
            v.seed = 50_000 + 97 * i + k
            v.label = "verify:variant"
            cases.append(SuiteCase("variants", v, f"T{i}v{k}"))
    for k in range(max(3, cfg.verification_seeds * 2)):
        cases.append(SuiteCase("nominal", Scenario(seed=90_000 + k, label="verify:nominal"), f"N{k}"))
    for i, d in enumerate(passed):
        sc = Scenario.from_dict(d)
        sc.label = "verify:regression"
        cases.append(SuiteCase("regression", sc, f"R{i}"))
    if cfg.holdout_scenarios and targets:
        pool = ScenarioPool(targets, passed, p_failure=0.8, p_passed=0.2, train_duration_s=8.0)
        rng = np.random.default_rng(cfg.seed + 777_000)
        for k in range(cfg.holdout_scenarios):
            sc = pool(rng)
            sc.label = "verify:holdout"
            cases.append(SuiteCase("holdout", sc, f"H{k}"))
    return cases


def mcnemar_p(b_only: int, c_only: int) -> float:
    """Exact two-sided McNemar test on discordant pairs (baseline-only passes vs candidate-only passes)."""
    n = b_only + c_only
    if n == 0:
        return 1.0
    k = min(b_only, c_only)
    p = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def evaluate_gate(pairs: dict[str, list[tuple[dict, dict]]], cfg: RunConfig) -> dict:
    """pairs[suite] = [(baseline_metrics, candidate_metrics), ...] on identical scenarios."""
    def rate(ms):
        return float(np.mean([m["passed"] for m in ms])) if ms else None

    suites = {}
    for name, ps in pairs.items():
        b = [p[0] for p in ps]
        c = [p[1] for p in ps]
        b_only = sum(1 for x, y in ps if x["passed"] and not y["passed"])
        c_only = sum(1 for x, y in ps if y["passed"] and not x["passed"])
        suites[name] = {
            "n": len(ps), "baseline_pass_rate": rate(b), "candidate_pass_rate": rate(c),
            "baseline_falls": sum(m["fell"] for m in b), "candidate_falls": sum(m["fell"] for m in c),
            "baseline_mean_distance": round(float(np.mean([m["distance_m"] for m in b])), 3) if b else None,
            "candidate_mean_distance": round(float(np.mean([m["distance_m"] for m in c])), 3) if c else None,
            "baseline_mean_max_tilt": round(float(np.mean([m["max_tilt_deg"] for m in b])), 2) if b else None,
            "candidate_mean_max_tilt": round(float(np.mean([m["max_tilt_deg"] for m in c])), 2) if c else None,
            "fixed": c_only, "broken": b_only, "mcnemar_p": round(mcnemar_p(b_only, c_only), 5),
        }

    checks = []
    fail_pairs = pairs.get("target", []) + pairs.get("variants", [])
    fb = rate([p[0] for p in fail_pairs]) or 0.0
    fc = rate([p[1] for p in fail_pairs]) or 0.0
    checks.append({"name": "failure_suite_improvement",
                   "detail": f"pass rate on target+variants {fb:.0%} -> {fc:.0%} (need +{cfg.min_improvement:.0%})",
                   "passed": bool(fail_pairs) and (fc - fb) >= cfg.min_improvement - 1e-9})

    nom = pairs.get("nominal", [])
    nb_pass = all(p[0]["passed"] for p in nom)
    nc_pass = all(p[1]["passed"] for p in nom) if nb_pass else True
    nb_d = float(np.mean([p[0]["distance_m"] for p in nom])) if nom else 0.0
    nc_d = float(np.mean([p[1]["distance_m"] for p in nom])) if nom else 0.0
    ratio = nc_d / nb_d if nb_d > 0 else 0.0
    checks.append({"name": "nominal_no_degradation",
                   "detail": f"nominal all-pass baseline={nb_pass} candidate={all(p[1]['passed'] for p in nom)}; "
                             f"distance ratio {ratio:.2f} (need >= {cfg.min_nominal_distance_ratio})",
                   "passed": nc_pass and ratio >= cfg.min_nominal_distance_ratio})

    reg = pairs.get("regression", [])
    base_passed = [p for p in reg if p[0]["passed"]]
    broken = sum(1 for p in base_passed if not p[1]["passed"])
    reg_rate = broken / len(base_passed) if base_passed else 0.0
    checks.append({"name": "regression_suite",
                   "detail": f"{broken}/{len(base_passed)} previously-passing scenarios now fail "
                             f"({reg_rate:.0%}, max {cfg.max_regression_rate:.0%})",
                   "passed": reg_rate <= cfg.max_regression_rate + 1e-9})

    invalid = any(p[1].get("failure_reason") == "invalid_state" for ps in pairs.values() for p in ps)
    checks.append({"name": "no_invalid_states", "detail": "candidate produced no non-finite physics states" if not invalid
                   else "candidate produced invalid (non-finite) physics states", "passed": not invalid})

    passed = all(c["passed"] for c in checks)
    return {"passed": passed, "checks": checks, "suites": suites,
            "failure_suite": {"baseline_pass_rate": fb, "candidate_pass_rate": fc, "n": len(fail_pairs)}}


def run_paired(cases: list[SuiteCase], run_case: Callable[[SuiteCase, str], dict], baseline_v: str,
               candidate_v: str) -> dict[str, list[tuple[dict, dict]]]:
    pairs: dict[str, list[tuple[dict, dict]]] = {}
    for case in cases:
        mb = run_case(case, baseline_v)
        mc = run_case(case, candidate_v)
        pairs.setdefault(case.suite, []).append((mb, mc))
    return pairs
