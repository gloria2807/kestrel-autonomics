"""Adaptive weakness search.

Phase 1 - boundary probing: for every disturbance line (family + direction) Kestrel first tests
the maximum allowed severity. If the robot survives, the line is marked robust. Otherwise it
bisects severity to locate the failure boundary (the weakest condition that breaks the robot).
Lines are interleaved so every family is covered early.

Phase 2 - exploitation: a UCB1 bandit chooses between operators that use what was learned:
  * phase_sweep - replay a near-boundary push at different gait phases (timing matters)
  * combine     - stack two individually-survivable disturbances (interaction failures)
  * refine      - shave severity off a known failure to find a tighter minimal failure
The operator reward is "did this produce a new failure?", so the search spends budget where
failures are being found. Every proposal carries a human-readable rationale.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from simulation.scenario import Push, Scenario

PUSH_DURATION = 0.15
PUSH_START = 2.0
RESOLUTION = 0.125


def push_magnitude(s: float) -> float:
    return 40.0 + 360.0 * s


@dataclass
class Line:
    name: str
    family: str
    direction: Optional[float] = None
    unit: str = ""

    def physical(self, s: float) -> str:
        f = self.family
        if f == "push":
            return f"{push_magnitude(s):.0f} N"
        if f == "slippery":
            return f"friction {1.0 - 0.93 * s:.2f}"
        if f == "rough_terrain":
            return f"{0.08 * s * 100:.1f} cm bumps"
        if f == "obstacle":
            return f"{0.15 * s * 100:.1f} cm step"
        if f == "payload":
            return f"{10 * s:.1f} kg"
        if f == "motor_weakness":
            return f"{(1 - 0.7 * s) * 100:.0f}% motor strength"
        return f"s={s:.2f}"


LINES = [
    Line("push_left", "push", 90.0),
    Line("push_right", "push", 270.0),
    Line("push_front", "push", 0.0),
    Line("push_back", "push", 180.0),
    Line("push_diag", "push", 135.0),
    Line("slippery", "slippery"),
    Line("rough_terrain", "rough_terrain"),
    Line("obstacle", "obstacle"),
    Line("payload", "payload"),
    Line("motor_weakness", "motor_weakness"),
]
LINE_BY_NAME = {l.name: l for l in LINES}


def apply_line(sc: Scenario, line: Line, s: float, push_start: float = PUSH_START) -> Scenario:
    s = float(np.clip(s, 0.0, 1.0))
    if line.family == "push":
        sc.pushes.append(Push(round(push_magnitude(s), 1), line.direction, round(push_start, 3), PUSH_DURATION))
        sc.pushes.sort(key=lambda p: p.start_s)
    elif line.family == "slippery":
        sc.friction = round(1.0 - 0.93 * s, 4)
    elif line.family == "rough_terrain":
        sc.terrain_roughness_m = round(0.08 * s, 4)
        sc.terrain_seed = 7
    elif line.family == "obstacle":
        sc.obstacle_height_m = round(0.15 * s, 4)
        sc.obstacle_x_m = 1.2
    elif line.family == "payload":
        sc.payload_kg = round(10.0 * s, 3)
        sc.payload_offset_m = 0.12
    elif line.family == "motor_weakness":
        sc.motor_strength = round(1.0 - 0.7 * s, 4)
    return sc


@dataclass
class Proposal:
    scenario: Scenario
    phase: str           # probe | exploit
    operator: str        # probe | phase_sweep | combine | refine
    line: str            # line name or "a+b"
    severity: float
    rationale: str
    components: list = field(default_factory=list)  # [(line, severity)] for combos

    def to_dict(self) -> dict:
        return {"phase": self.phase, "operator": self.operator, "line": self.line,
                "severity": round(self.severity, 4), "rationale": self.rationale,
                "components": self.components}


@dataclass
class LineState:
    lo: float = 0.0               # highest severity known to pass
    hi: Optional[float] = None    # lowest severity known to fail
    tested: list = field(default_factory=list)
    done: bool = False
    robust: bool = False


class AdaptiveSearch:
    def __init__(self, seed: int = 0, lines: Optional[list[Line]] = None, probe_fraction: float = 0.75,
                 focus: Optional[list[Proposal]] = None):
        self.rng = np.random.default_rng(seed)
        self.lines = list(lines or LINES)
        # Incident focus: reproduce reported conditions first, and probe the implicated lines first.
        self.focus_queue: list[Proposal] = list(focus or [])
        focus_lines = [f.line for f in self.focus_queue]
        self.lines.sort(key=lambda l: (0 if l.name in focus_lines else 1, LINES.index(l) if l in LINES else 99))
        self.state = {l.name: LineState() for l in self.lines}
        self.probe_fraction = probe_fraction
        self.ops = ["phase_sweep", "combine", "refine"]
        self.op_n = {o: 0 for o in self.ops}
        self.op_r = {o: 0.0 for o in self.ops}
        self.failures: list[Proposal] = []
        self.seen: set[str] = set()
        self.n = 0
        self.counter = 0

    # ---- bookkeeping ----------------------------------------------------------------------
    def update(self, prop: Proposal, passed: bool) -> None:
        self.n += 1
        key = prop.scenario.key()
        new_failure = (not passed) and key not in self.seen
        self.seen.add(key)
        if not passed:
            self.failures.append(prop)
        if prop.operator in ("probe", "reproduce") and prop.line in self.state:
            st = self.state[prop.line]
            st.tested.append((prop.severity, passed))
            if passed:
                st.lo = max(st.lo, prop.severity)
                if prop.severity >= 1.0:
                    st.done, st.robust = True, True
            else:
                st.hi = prop.severity if st.hi is None else min(st.hi, prop.severity)
            if st.hi is not None and st.hi - st.lo <= RESOLUTION + 1e-9:
                st.done = True
        else:
            self.op_n[prop.operator] += 1
            self.op_r[prop.operator] += 1.0 if new_failure else 0.0

    def boundaries(self) -> dict:
        out = {}
        for l in self.lines:
            st = self.state[l.name]
            out[l.name] = {
                "family": l.family, "direction_deg": l.direction,
                "max_pass_severity": st.lo, "min_fail_severity": st.hi,
                "max_pass_physical": l.physical(st.lo) if any(ok for _, ok in st.tested) else None,
                "min_fail_physical": l.physical(st.hi) if st.hi is not None else None,
                "robust_within_limits": st.robust, "experiments": len(st.tested), "resolved": st.done,
            }
        return out

    # ---- proposals ------------------------------------------------------------------------
    def _base(self) -> Scenario:
        self.counter += 1
        return Scenario(seed=1000 + self.counter, label="search")

    def propose(self, budget_left: int, budget_total: int) -> Optional[Proposal]:
        if self.focus_queue:
            return self.focus_queue.pop(0)
        probes_open = [l for l in self.lines if not self.state[l.name].done]
        probe_budget = int(budget_total * self.probe_fraction)
        if probes_open and (self.n < probe_budget or not self.failures):
            line = min(probes_open, key=lambda l: (len(self.state[l.name].tested), self.lines.index(l)))
            return self._probe(line)
        if not self.failures and not probes_open:
            return None  # nothing left to explore and nothing to exploit
        for _ in range(12):
            prop = self._exploit()
            if prop is not None and prop.scenario.key() not in self.seen:
                return prop
        return self._probe(probes_open[0]) if probes_open else None

    def _probe(self, line: Line) -> Proposal:
        st = self.state[line.name]
        if not st.tested:
            s = 1.0
            why = f"{line.name}: testing maximum allowed severity ({line.physical(1.0)}) to see if this line can break the robot at all"
        else:
            hi = st.hi if st.hi is not None else 1.0
            s = (st.lo + hi) / 2
            why = (f"{line.name}: bisecting failure boundary - passes at {line.physical(st.lo)}, "
                   f"fails at {line.physical(hi)} -> testing {line.physical(s)}")
        sc = apply_line(self._base(), line, s)
        return Proposal(sc, "probe", "probe", line.name, s, why, [(line.name, s)])

    def _ucb_op(self) -> str:
        total = sum(self.op_n.values()) + 1
        best, best_v = None, -1e9
        for o in self.ops:
            if self.op_n[o] == 0:
                return o
            v = self.op_r[o] / self.op_n[o] + math.sqrt(2 * math.log(total) / self.op_n[o])
            if v > best_v:
                best, best_v = o, v
        return best

    def _exploit(self) -> Optional[Proposal]:
        op = self._ucb_op()
        stats = f"(UCB: {op} {self.op_r[op]:.0f}/{self.op_n[op]} new failures)"
        if op == "phase_sweep":
            push_lines = [l for l in self.lines if l.family == "push" and self.state[l.name].hi is not None]
            if not push_lines:
                return None
            line = push_lines[int(self.rng.integers(len(push_lines)))]
            st = self.state[line.name]
            s = st.lo if st.lo > 0 else st.hi * 0.9
            start = float(self.rng.uniform(1.0, 5.5))
            sc = apply_line(self._base(), line, s, push_start=start)
            why = (f"phase_sweep {stats}: {line.name} at {line.physical(s)} survived at t={PUSH_START}s; "
                   f"re-testing at t={start:.2f}s (different gait phase)")
            return Proposal(sc, "exploit", op, line.name, s, why, [(line.name, s)])
        if op == "combine":
            cands = [l for l in self.lines if self.state[l.name].tested]
            if len(cands) < 2:
                return None
            i, j = self.rng.choice(len(cands), 2, replace=False)
            a, b = cands[i], cands[j]
            if a.family == b.family and a.family != "push":
                return None
            comps = []
            sc = self._base()
            for k, l in enumerate((a, b)):
                st = self.state[l.name]
                ref = st.hi if st.hi is not None else 1.0
                s = round(float(np.clip(ref * self.rng.uniform(0.5, 0.8), 0.05, 1.0)), 3)
                start = PUSH_START + 1.5 * k
                apply_line(sc, l, s, push_start=start)
                comps.append((l.name, s))
            why = (f"combine {stats}: {a.name}@{a.physical(comps[0][1])} + {b.name}@{b.physical(comps[1][1])}, "
                   f"each below its own failure boundary - probing interaction effects")
            return Proposal(sc, "exploit", op, f"{a.name}+{b.name}", max(c[1] for c in comps), why, comps)
        if op == "refine":
            if not self.failures:
                return None
            # Refine the mildest known failures: they say the most about where the boundary really is.
            ranked = sorted(self.failures, key=lambda f: f.severity)[: max(3, len(self.failures) // 3)]
            base = ranked[int(self.rng.integers(len(ranked)))]
            factor = float(self.rng.uniform(0.8, 0.95))
            sc = self._base()
            comps = []
            for k, (ln, s) in enumerate(base.components):
                l = LINE_BY_NAME[ln]
                s2 = round(s * factor, 3)
                start = base.scenario.pushes[k].start_s if l.family == "push" and k < len(base.scenario.pushes) else PUSH_START
                apply_line(sc, l, s2, push_start=start if l.family == "push" else PUSH_START)
                comps.append((ln, s2))
            why = (f"refine {stats}: known failure '{base.scenario.describe()}' -> reducing severity by "
                   f"{(1 - factor) * 100:.0f}% to find a tighter minimal failure")
            return Proposal(sc, "exploit", op, base.line, max(c[1] for c in comps), why, comps)
        return None


def is_targetable(prop_line: str, severity: float, boundaries: dict, margin: float = 0.3) -> bool:
    """A failure is a training target if it lies within `margin` severity of the highest severity the
    baseline is known to survive on that line - i.e. just past the failure boundary, where a better
    controller can plausibly succeed. Far-beyond-boundary failures (e.g. the 400 N max probe) and
    failures on lines whose boundary was never located are reported as weaknesses but not targeted.
    Combination failures are built from individually-survivable components, so they are targeted."""
    if "+" in prop_line:
        return True
    b = boundaries.get(prop_line)
    if not b or b["min_fail_severity"] is None or b["max_pass_physical"] is None:
        return False
    return severity <= b["max_pass_severity"] + margin + 1e-9


def severity_from_physical(line_name: str, value: float) -> float:
    """Inverse of Line.physical: map a reported physical value to this line's 0..1 severity."""
    fam = LINE_BY_NAME[line_name].family
    if fam == "push":
        s = (value - 40.0) / 360.0
    elif fam == "slippery":
        s = (1.0 - value) / 0.93
    elif fam == "rough_terrain":
        s = value / 0.08
    elif fam == "obstacle":
        s = value / 0.15
    elif fam == "payload":
        s = value / 10.0
    elif fam == "motor_weakness":
        s = (1.0 - value) / 0.7
    else:
        raise ValueError(fam)
    return float(np.clip(s, 0.0, 1.0))


def focus_proposals(focus: list[dict]) -> list[Proposal]:
    """Turn validated incident hypotheses ({line, severity, quote}) into 'reproduce' proposals.
    Values are re-validated here: incident data never bypasses the scenario limits."""
    out = []
    for i, f in enumerate(focus or []):
        line = LINE_BY_NAME.get(str(f.get("line")))
        if line is None:
            continue
        sev = float(np.clip(float(f.get("severity", 0.5)), 0.0, 1.0))
        sc = apply_line(Scenario(seed=500 + i, label="incident"), line, sev).validate()
        quote = str(f.get("quote", ""))[:160]
        why = (f"reproduce reported incident: {line.name} at {line.physical(sev)}"
               + (f' (report: "{quote}")' if quote else ""))
        out.append(Proposal(sc, "focus", "reproduce", line.name, sev, why, [(line.name, sev)]))
    return out
