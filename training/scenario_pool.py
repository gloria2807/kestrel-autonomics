"""Training scenario distribution built from discovered failures (picklable for subprocess envs)."""
from __future__ import annotations

import copy

import numpy as np

from simulation.scenario import LIMITS, Push, Scenario


def _clip(v, lo, hi):
    return float(min(max(v, lo), hi))


class ScenarioPool:
    """Samples training scenarios: jittered failures, regression (passed) scenarios and nominal.

    Jitter is applied so that the policy learns the failure *class* (e.g. lateral pushes of
    ~200 N during the gait) rather than memorising one exact trajectory.
    """

    def __init__(self, failures: list[dict], passed: list[dict], p_failure: float = 0.65,
                 p_passed: float = 0.2, train_duration_s: float = 5.5, severity_scale=(0.7, 1.1)):
        self.failures = failures
        self.passed = passed
        self.p_failure = p_failure if failures else 0.0
        self.p_passed = p_passed if passed else 0.0
        self.train_duration_s = train_duration_s
        self.severity_scale = severity_scale

    def jitter(self, sc: Scenario, rng: np.random.Generator) -> Scenario:
        s = copy.deepcopy(sc)
        k = float(rng.uniform(*self.severity_scale))
        dur = self.train_duration_s
        new_pushes = []
        for p in s.pushes:
            dur_p = _clip(p.duration_s, *LIMITS["push_duration_s"])
            mag = _clip(p.magnitude_n * k, 0.0, min(LIMITS["push_magnitude_n"][1], LIMITS["push_impulse_ns"][1] / dur_p))
            start = _clip(rng.uniform(1.2, dur - 1.8), LIMITS["push_start_s"][0], dur - dur_p - 0.5)
            new_pushes.append(Push(mag, p.direction_deg + float(rng.normal(0, 15)), start, dur_p))
        new_pushes.sort(key=lambda p: p.start_s)
        # Keep pushes separated in time after re-timing.
        for i in range(1, len(new_pushes)):
            new_pushes[i].start_s = _clip(max(new_pushes[i].start_s, new_pushes[i - 1].start_s + 0.6),
                                          0.5, dur - new_pushes[i].duration_s - 0.1)
        s.pushes = new_pushes
        s.friction = _clip(1.0 - (1.0 - s.friction) * k, *LIMITS["friction"])
        s.terrain_roughness_m = _clip(s.terrain_roughness_m * k, *LIMITS["terrain_roughness_m"])
        s.terrain_seed = int(rng.integers(0, 10_000))
        s.obstacle_height_m = _clip(s.obstacle_height_m * k, *LIMITS["obstacle_height_m"])
        s.obstacle_x_m = _clip(s.obstacle_x_m + rng.uniform(-0.3, 0.3), *LIMITS["obstacle_x_m"])
        s.payload_kg = _clip(s.payload_kg * k, *LIMITS["payload_kg"])
        s.motor_strength = _clip(1.0 - (1.0 - s.motor_strength) * k, *LIMITS["motor_strength"])
        s.duration_s = dur
        s.seed = int(rng.integers(0, 1_000_000))
        s.label = "train"
        return s.validate()

    def __call__(self, rng: np.random.Generator) -> Scenario:
        u = rng.random()
        if u < self.p_failure:
            base = Scenario.from_dict(self.failures[int(rng.integers(len(self.failures)))])
        elif u < self.p_failure + self.p_passed:
            base = Scenario.from_dict(self.passed[int(rng.integers(len(self.passed)))])
        else:
            base = Scenario()
        return self.jitter(base, rng)
