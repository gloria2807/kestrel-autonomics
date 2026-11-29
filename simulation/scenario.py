"""Scenario (disturbance) specification with hard validation.

A Scenario fully determines one simulated experiment: given the same Scenario and policy,
MuJoCo produces the same result (the physics is deterministic, initial-state noise is seeded).
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from typing import Any

# ---- Hard physical limits enforced in code (see SAFETY.md) -------------------------------
LIMITS = {
    "push_magnitude_n": (0.0, 450.0),
    "push_duration_s": (0.02, 0.5),
    "push_start_s": (0.5, 7.0),
    "push_impulse_ns": (0.0, 90.0),     # magnitude * duration
    "max_pushes": 3,
    "friction": (0.05, 2.0),
    "terrain_roughness_m": (0.0, 0.08),
    "obstacle_height_m": (0.0, 0.15),
    "obstacle_x_m": (0.4, 3.0),
    "payload_kg": (0.0, 10.0),
    "payload_offset_m": (-0.2, 0.2),
    "motor_strength": (0.3, 1.3),
    "duration_s": (1.0, 15.0),
}


class ScenarioValidationError(ValueError):
    pass


def _check(name: str, value: float, lo: float, hi: float) -> None:
    if not isinstance(value, (int, float)) or math.isnan(value) or math.isinf(value):
        raise ScenarioValidationError(f"{name} must be a finite number, got {value!r}")
    if value < lo - 1e-9 or value > hi + 1e-9:
        raise ScenarioValidationError(f"{name}={value} outside allowed range [{lo}, {hi}]")


@dataclass
class Push:
    magnitude_n: float
    direction_deg: float  # 0 = robot forward (+x), 90 = robot left (+y)
    start_s: float = 2.0
    duration_s: float = 0.15

    def validate(self) -> None:
        _check("push.magnitude_n", self.magnitude_n, *LIMITS["push_magnitude_n"])
        _check("push.duration_s", self.duration_s, *LIMITS["push_duration_s"])
        _check("push.start_s", self.start_s, *LIMITS["push_start_s"])
        _check("push.direction_deg", self.direction_deg, -360.0, 360.0)
        _check("push.impulse_ns", self.magnitude_n * self.duration_s, *LIMITS["push_impulse_ns"])


@dataclass
class Scenario:
    pushes: list[Push] = field(default_factory=list)
    friction: float = 1.0
    terrain_roughness_m: float = 0.0
    terrain_seed: int = 0
    obstacle_height_m: float = 0.0
    obstacle_x_m: float = 1.2
    payload_kg: float = 0.0
    payload_offset_m: float = 0.0  # +x = forward of torso centre
    motor_strength: float = 1.0
    duration_s: float = 8.0
    seed: int = 0  # initial-state noise seed
    label: str = "nominal"

    def validate(self) -> "Scenario":
        if len(self.pushes) > LIMITS["max_pushes"]:
            raise ScenarioValidationError(f"at most {LIMITS['max_pushes']} pushes allowed")
        _check("duration_s", self.duration_s, *LIMITS["duration_s"])
        for p in self.pushes:
            p.validate()
            if p.start_s + p.duration_s > self.duration_s:
                raise ScenarioValidationError("push must end before the episode ends")
        _check("friction", self.friction, *LIMITS["friction"])
        _check("terrain_roughness_m", self.terrain_roughness_m, *LIMITS["terrain_roughness_m"])
        _check("obstacle_height_m", self.obstacle_height_m, *LIMITS["obstacle_height_m"])
        _check("obstacle_x_m", self.obstacle_x_m, *LIMITS["obstacle_x_m"])
        _check("payload_kg", self.payload_kg, *LIMITS["payload_kg"])
        _check("payload_offset_m", self.payload_offset_m, *LIMITS["payload_offset_m"])
        _check("motor_strength", self.motor_strength, *LIMITS["motor_strength"])
        if not isinstance(self.seed, int) or not isinstance(self.terrain_seed, int):
            raise ScenarioValidationError("seeds must be integers")
        return self

    # ---- serialisation ------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Scenario":
        d = dict(d)
        pushes = [Push(**p) for p in d.pop("pushes", [])]
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(pushes=pushes, **known)

    def key(self) -> str:
        """Stable content hash (excluding the label) used for dedup and traceability."""
        d = self.to_dict()
        d.pop("label", None)
        blob = json.dumps(d, sort_keys=True, default=float)
        return hashlib.sha1(blob.encode()).hexdigest()[:12]

    def families(self) -> list[str]:
        f = []
        if self.pushes:
            f.append("push")
        if self.friction < 0.7:
            f.append("slippery")
        if self.terrain_roughness_m > 0.005:
            f.append("rough_terrain")
        if self.obstacle_height_m > 0.01:
            f.append("obstacle")
        if self.payload_kg > 0.2:
            f.append("payload")
        if self.motor_strength < 0.95:
            f.append("motor_weakness")
        return f or ["nominal"]

    def describe(self) -> str:
        parts = []
        for p in self.pushes:
            parts.append(f"push {p.magnitude_n:.0f}N@{p.direction_deg:.0f}deg t={p.start_s:.2f}s/{p.duration_s:.2f}s")
        if self.friction != 1.0:
            parts.append(f"friction {self.friction:.2f}")
        if self.terrain_roughness_m > 0:
            parts.append(f"terrain +/-{self.terrain_roughness_m*100:.1f}cm")
        if self.obstacle_height_m > 0:
            parts.append(f"step {self.obstacle_height_m*100:.1f}cm@x={self.obstacle_x_m:.1f}m")
        if self.payload_kg > 0:
            parts.append(f"payload {self.payload_kg:.1f}kg@{self.payload_offset_m:+.2f}m")
        if self.motor_strength != 1.0:
            parts.append(f"motors {self.motor_strength*100:.0f}%")
        return ", ".join(parts) or "nominal (no disturbance)"
