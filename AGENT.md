# Kestrel agent

**Track:** Open Track (robotics in simulation). **Optional challenge:** Physical AI (Cyberwave), not entered unless an adapter ships.

Kestrel is an autonomous reliability agent for legged robots. It decides what to test, runs the
physics, trains a fix, decides whether the fix is good enough, and records every step. A human only
reads the result, or presses the kill switch.

## What starts it: no human required

| Trigger | How | Human needed? |
|---|---|---|
| **Sentinel schedule** | The backend starts the Sentinel at boot. A hardening cycle runs every `KESTREL_SENTINEL_INTERVAL_MIN` (default 6 h), each with a new seed, so a new region of the search gets explored | No |
| **Incident inbox** | Any `.txt/.md/.eml/.json/.transcript` file dropped into `inbox/incidents/` is parsed, queued and turned into a run that reproduces the reported conditions first | No (the report comes from the field) |
| UI / CLI / API | "Start Autopilot", `python kestrel.py autopilot`, `POST /api/runs` | Optional, for on-demand runs |

## The loop

```
trigger ─► verify_baseline_integrity ─► [parse_incident] ─► baseline ─► search loop ─► analyse_failures
          (propose_next_experiment ⇄ run_experiment, adaptive)          │
                                                                        ▼
report ◄─ promote_candidate / reject_candidate ◄─ verify_candidate ◄─ train_candidate (bounded retry)
```

## Tools (every call is recorded in the run receipt)

Each tool call is written to `traces/<run>/trace.jsonl` and to the `tool_calls` table as
`{step, stage, tool, saw, decided, args, result, status, duration_s, cpu_s, cost_so_far}`.

| Tool | What it does | Side effects | Permission scope |
|---|---|---|---|
| `verify_baseline_integrity` | Re-hash the read-only baseline policy | none | read `policies/baseline/` |
| `parse_incident` | Untrusted report → validated physical conditions | none (instructions in the report are ignored) | read report text only |
| `propose_next_experiment` | Breaking-point bisection + UCB1 bandit (phase sweep / combine / refine) | none | in-memory search state |
| `run_experiment` | Simulate one validated scenario in a fresh MuJoCo model | writes one trace file | write `traces/<run>/` |
| `analyse_failures` | Choose training targets near the breaking point; build the regression suite | DB row | write DB |
| `train_candidate` | PPO fine-tune in an isolated subprocess | new candidate checkpoint | write `policies/candidates/<run>/` only |
| `verify_candidate` | Paired baseline vs candidate on identical seeded suites; outcome-only gate | DB rows, traces | write `traces/`, DB |
| `promote_candidate` | Mark a verified candidate active (pointer file) | `policies/promoted.json` | **refused in code** unless verified and hash unchanged |
| `reject_candidate` | Record the rejection; the baseline stays active | DB row | write DB |
| `write_report` | Readiness report from persisted records | `reports/<run>.md/.json` | write `reports/` |

The agent cannot: modify the baseline, write outside `experiments/ policies/ traces/ reports/ inbox/`,
raise its own budgets, lower the gate, send messages, access the network (except the optional
Anthropic API call for report parsing), or start work while the kill switch is engaged.

## Models and libraries

| Component | What | Notes |
|---|---|---|
| Physics | MuJoCo 3/4 | 12-DOF quadruped, 4 ms timestep, 50 Hz control |
| RL | Stable-Baselines3 PPO, PyTorch (CPU) | 128×128 MLP; the action head starts at zero, so training begins as the baseline |
| Baseline controller | Central pattern generator (diagonal trot) | open-loop, written by us |
| Search | Bisection + UCB1 bandit | written by us |
| Report parser (optional) | Claude `claude-opus-5-5` via the Anthropic Python SDK; structured JSON output; server-side refusal fallback | off by default; the offline rule parser needs no key |
| Backend / UI | FastAPI, SQLite; React + Three.js | |

## Autonomy and bounds

- **Bounded:** experiments per run, PPO steps, training attempts (bounded retry), wall clock per experiment, training and run, Sentinel cycles per day, cooldown, one run at a time. Hard caps are in `common/safety.py`.
- **Self-correcting:** when the gate rejects a candidate, the agent reads which check failed and changes its next training plan. A regression leads to more rehearsal of passing scenarios and a stronger pull toward the baseline gait; too little improvement leads to more focus on the failures. In the sample run this turned a rejected candidate (4 regressions) into a promoted one (failures 7% → 79%).
- **Self-healing:** a failed experiment is retried (bounded) and then surfaced; a failed training attempt is retried; a backend restart marks runs `interrupted` and they resume from persisted state. `--chaos` injects faults to show this.
- **Stops cleanly:** on completion, budget, kill switch or unrecoverable error, and always writes a report.

See [SAFETY.md](SAFETY.md) for enforcement details and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for internals.
