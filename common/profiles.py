"""Named run profiles. Every value is still validated by RunConfig against the hard caps."""
from __future__ import annotations

PUSH_LINES = ["push_left", "push_right", "push_front", "push_back", "push_diag"]

PROFILES: dict[str, dict] = {
    # Full autonomous run (~8 min on a 12-core laptop CPU).
    "default": {},
    # Faster run for trying Kestrel out (~5-6 min). Smaller PPO budget: candidates are often rejected by the gate.
    "quick": dict(max_experiments=36, training_timesteps=200_000, max_training_wall_s=420, max_training_attempts=2,
                  verification_seeds=1, holdout_scenarios=6),
    # For recording the demo video: the full learning budget (short PPO budgets produced candidates the
    # gate rightly rejected), with a smaller search. ~7 min; the video shows training as a labelled time-lapse.
    "demo": dict(max_experiments=40, holdout_scenarios=8, verification_seeds=1),
}


def profile_config(name: str, focus_lines: list[str] | None = None, **overrides) -> dict:
    if name not in PROFILES:
        raise ValueError(f"unknown profile {name!r}; choose from {sorted(PROFILES)}")
    cfg = dict(PROFILES[name])
    cfg["profile"] = name if name in ("default", "demo", "quick") else "custom"
    if focus_lines and cfg.get("lines"):
        # An incident's implicated lines are always searched, even in the restricted demo profile.
        cfg["lines"] = list(dict.fromkeys(list(focus_lines) + cfg["lines"]))[:10]
    cfg.update({k: v for k, v in overrides.items() if v is not None})
    return cfg
