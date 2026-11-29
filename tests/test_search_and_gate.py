from common.safety import RunConfig
from orchestrator.search import LINES, AdaptiveSearch, is_targetable
from orchestrator.verify import evaluate_gate, mcnemar_p


def _m(passed, dist=3.0, reason=None):
    return {"passed": passed, "fell": not passed, "distance_m": dist, "max_tilt_deg": 10.0,
            "failure_reason": reason or (None if passed else "fall")}


def test_search_probes_max_severity_first_and_covers_all_lines():
    s = AdaptiveSearch(seed=0)
    seen = []
    for _ in range(len(LINES)):
        p = s.propose(60, 60)
        assert p.operator == "probe" and p.severity == 1.0
        p.scenario.validate()
        seen.append(p.line)
        s.update(p, passed=False)
    assert sorted(seen) == sorted(l.name for l in LINES)


def test_search_bisects_using_previous_results():
    s = AdaptiveSearch(seed=0, lines=[LINES[0]])
    p = s.propose(60, 60); s.update(p, False)            # fails at 1.0
    p = s.propose(60, 60); assert p.severity == 0.5; s.update(p, True)
    p = s.propose(60, 60); assert p.severity == 0.75; s.update(p, False)
    p = s.propose(60, 60); assert p.severity == 0.625; s.update(p, False)
    b = s.boundaries()[LINES[0].name]
    assert b["max_pass_severity"] == 0.5 and b["min_fail_severity"] == 0.625 and b["resolved"]
    assert "bisecting" in p.rationale


def test_robust_line_stops_probing():
    s = AdaptiveSearch(seed=0, lines=[LINES[6]])
    p = s.propose(10, 10); s.update(p, True)
    assert s.boundaries()[LINES[6].name]["robust_within_limits"]
    assert s.propose(10, 10) is None  # nothing left to explore, no failures to exploit


def test_exploit_operators_generate_valid_new_scenarios():
    s = AdaptiveSearch(seed=1)
    outcomes = {}
    for i in range(60):
        p = s.propose(60 - i, 60)
        if p is None:
            break
        p.scenario.validate()
        sev = max(c[1] for c in p.components)
        ok = sev < 0.4  # synthetic robot: fails above 40% severity
        s.update(p, ok)
        outcomes[p.operator] = outcomes.get(p.operator, 0) + 1
    assert outcomes.get("probe", 0) > 0
    assert sum(v for k, v in outcomes.items() if k != "probe") > 0


def test_targetable_only_near_boundary():
    b = {"push_left": {"min_fail_severity": 0.375, "max_pass_severity": 0.25, "max_pass_physical": "130 N"}}
    assert is_targetable("push_left", 0.375, b)
    assert is_targetable("push_left", 0.5, b)
    assert not is_targetable("push_left", 1.0, b)
    assert is_targetable("push_left+slippery", 1.0, b)


CFG = RunConfig()


def test_gate_accepts_real_improvement():
    pairs = {"target": [(_m(False), _m(True))] * 6 + [(_m(False), _m(False))] * 2,
             "nominal": [(_m(True), _m(True))] * 4,
             "regression": [(_m(True), _m(True))] * 10}
    g = evaluate_gate(pairs, CFG)
    assert g["passed"], g["checks"]


def test_gate_rejects_worse_candidate():
    pairs = {"target": [(_m(True), _m(False))] * 3 + [(_m(False), _m(False))] * 3,
             "nominal": [(_m(True), _m(True))] * 4}
    assert not evaluate_gate(pairs, CFG)["passed"]


def test_gate_rejects_reward_hacking_without_task_improvement():
    # Candidate that does not change outcomes must be rejected regardless of any training reward.
    pairs = {"target": [(_m(False), _m(False))] * 8, "nominal": [(_m(True), _m(True))] * 4}
    assert not evaluate_gate(pairs, CFG)["passed"]


def test_gate_rejects_regressions_and_nominal_degradation():
    good_target = [(_m(False), _m(True))] * 8
    reg = {"target": good_target, "nominal": [(_m(True), _m(True))] * 4,
           "regression": [(_m(True), _m(False))] * 3 + [(_m(True), _m(True))] * 7}
    g = evaluate_gate(reg, CFG)
    assert not g["passed"] and not next(c for c in g["checks"] if c["name"] == "regression_suite")["passed"]
    nom = {"target": good_target, "nominal": [(_m(True, 3.0), _m(True, 1.5))] * 4}
    g = evaluate_gate(nom, CFG)
    assert not g["passed"] and not next(c for c in g["checks"] if c["name"] == "nominal_no_degradation")["passed"]


def test_mcnemar():
    assert mcnemar_p(0, 0) == 1.0
    assert mcnemar_p(0, 10) < 0.01
    assert mcnemar_p(5, 5) == 1.0
