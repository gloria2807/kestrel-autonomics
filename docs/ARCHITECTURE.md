# Kestrel architecture

## Processes

```
┌──────────── browser (optional) ────────────┐
│ React UI: 3D viewport (Three.js), charts,   │   REST: configure / start / kill / read
│ live log. Holds no run state; it only       │◄──────────────────────────────────────┐
│ displays it.                                │   SSE /api/events/stream (audit log)  │
└─────────────────────────────────────────────┘   WS  /ws/playground (live physics)   │
                                                                                        │
┌──────────────────────── backend process (python -m backend.app) ─────────────────────┴──┐
│ FastAPI ── RunManager ── Orchestrator thread (one active run)                             │
│                │              │ baseline → search → analysis → training → verify → report │
│                │              ├── simulation episodes run here, one MuJoCo model each      │
│                │              └── spawns ▼                                                 │
│                │        ┌──────── training subprocess (python -m training.train) ───────┐  │
│                │        │ SB3 PPO  ── SubprocVecEnv ──► n MuJoCo worker processes         │  │
│                │        │ writes progress.jsonl / model.zip / result.json; obeys kill flag │  │
│                │        └────────────────────────────────────────────────────────────────┘  │
│ SQLite (WAL): runs, experiments, events, policies, training_jobs, control                   │
└─────────────────────────────────────────────────────────────────────────────────────────────┘
files: experiments/ (db, kill flag)  policies/ (baseline, candidates, promoted.json)  traces/  reports/
```

The command line (`kestrel.py`) runs the same `RunManager` and `Orchestrator` in its own process without
the web server, writing to the same database.

**Why a backend thread plus a training subprocess, not a job queue?** Kestrel is a single-machine tool that
runs one autonomous job at a time. Simulation episodes take about 0.15 s, so a thread can run them with
little overhead, and it can share policy objects and the database connection. Training is the long,
CPU-heavy part, so it gets its own process. That keeps the API responsive while PPO runs, and lets the kill
switch terminate training cleanly. A job queue such as Celery or Redis would add infrastructure for no
benefit here. Durability comes from SQLite: every stage change, experiment and decision is saved as it
happens. After a crash, the run is marked `interrupted` and can be resumed.

## Simulation (`simulation/`)

| File | Responsibility |
|---|---|
| `robot.py` | Generates the K1 model for each scenario: a free-floating 8 kg torso; four legs, each with hip-abduction, hip-pitch and knee joints (12 degrees of freedom; 1.86 kg per leg, about 15.7 kg total with the head); joint servos with stiffness 70 and a 33 N·m torque limit; a 10 × 6 m height-map floor; an optional step obstacle and payload. Timestep 4 ms, policy acts at 50 Hz. Friction, payload and motor strength are set in the model itself, not added on screen. Compiled models are cached. |
| `gait.py` | The baseline controller: a 2 Hz diagonal-trot central pattern generator (hip swing ±0.26 rad, knee lift 0.55 rad, 0.6 s ramp-up). It has no balance feedback. |
| `scenario.py` | A `Scenario` is a dataclass describing one experiment: pushes, friction, terrain, obstacle, payload, motor strength, seed. `LIMITS` holds the hard bounds and `validate()` enforces them. `key()` is a content hash used to de-duplicate scenarios and trace them back. |
| `env.py` | The Gymnasium environment. Observation (48 values): gravity direction and velocities in the body frame, height, joint angles relative to standing, joint velocities, gait phase, previous action. Action (12 values in [-1, 1]) is scaled per joint (abduction 0.5 rad, hip and knee 0.35 rad) and **added** to the gait's joint targets, so an action of zero reproduces the baseline exactly. Pushes are applied as forces on the torso. Reward: forward-speed tracking, staying upright, an alive bonus, and penalties for sideways speed, body rotation rate, action size, action changes and falling (−30). |
| `metrics.py` | `EpisodeMonitor`: tracks tilt, height, torso contact, energy and foot contacts every control step. It decides fall / no recovery / task incomplete / instability from fixed thresholds, measures recovery time after each push, and stores `state_at_failure`. |
| `policy.py` | `BaselinePolicy` (always outputs zero), `PPOResidualPolicy` (an SB3 model, deterministic), `run_episode` (one episode run to completion, with the robot left in place for 1 s after a fall so the replay shows it), `scene_description` (the model's geometry for the frontend) and `write_trace`. |

A **trace** is JSON containing the scene geometry (every geom with its body, local pose, size and colour, plus
the height-map), frames at 25 Hz (`[t, x y z qw qx qy qz × 13 bodies]`), telemetry (tilt, height, x, vx,
push force, foot contacts, correction size) and the final metrics. The frontend builds one Three.js mesh per
MuJoCo geom and moves each body to its recorded pose. It never animates the robot on its own.

## Search (`orchestrator/search.py`)

There are 10 *lines*, each a disturbance family with a severity from 0 to 1 that maps to a physical value,
e.g. push force = 40 + 360·s N.

- **Probing.** Lines are tested in turn. The first probe on each line uses s = 1. If the robot survives, the line is marked robust. If it fails, Kestrel bisects between the highest passing and lowest failing severity until the gap is 0.125 or less. Probing uses at most 75% of the budget, unless no failure has been found yet.
- **Exploiting.** UCB1 chooses between `phase_sweep`, `combine` and `refine`. Its reward is 1 when an experiment produces a failure not seen before (by scenario hash). Repeated proposals are skipped.
- **Targeting** (`is_targetable`). A failure is a training target if its severity is at most the line's highest passing severity + 0.3. Combined-disturbance failures are always targets.
- **Resume.** The search is rebuilt by replaying `propose()` and `update()` over the outcomes already saved. This is deterministic given the seed.

## Training (`training/`)

`train.py` reads a job JSON, builds `ScenarioPool` copies in `SubprocVecEnv` workers (8 by default), and creates
PPO with a 128×128 network for both policy and value, initial log standard deviation −1.2, n_steps 512,
batch size 1024, 8 epochs, learning rate 3e-4 and γ 0.99. It then sets the action head's weights and bias to
zero, so the fresh network behaves exactly like the baseline (`zero_residual_init`, which is tested). A
`KestrelCallback` appends real rollout statistics to `progress.jsonl` after each rollout. It stops on the
kill flag (without saving a checkpoint) or when the wall-clock budget is reached. A retry loads the previous
candidate and continues training (`init_from`).

`ScenarioPool` samples 65% failures, 20% passing scenarios and 15% nominal. Each sample is varied: severity
scaled ×0.7–1.1, push direction ±15°, push timing re-randomised, new terrain and initial-state seeds. Every
sample is validated before use.

## Verification (`orchestrator/verify.py`)

`build_suites` builds the suites from the targets and passing scenarios:

- `target`: the exact failing scenarios
- `variants`: the same failures with `verification_seeds` new initial-state seeds each
- `nominal`: normal conditions
- `regression`: scenarios the baseline passed
- `holdout`: varied samples drawn with a separate random-number generator

Baseline results are cached per case, so a retry doesn't re-run them. `evaluate_gate` computes per-suite pass
rates, fixed and broken counts, and exact McNemar p-values, then four checks: failure-suite improvement,
normal walking not degraded, regression rate, and no invalid states. The gate is computed from outcomes only.

## Persistence (`common/db.py`)

| Table | Key columns |
|---|---|
| `runs` | id, mode, status (`pending`, `running`, `completed`, `killed`, `failed`, `interrupted`, `budget_exhausted`), stage, config, summary, report path, heartbeat |
| `experiments` | id, run, index, kind (`baseline`, `search`, `verify_<suite>`), status (`pending`, `running`, `passed`, `failed`, `error`, `cancelled`), policy version, scenario JSON and hash, line, severity, decision and rationale, metrics, failure reason, trace path, error, attempts, timestamps |
| `events` | Append-only audit log: run, timestamp, level, stage, type, message, data JSON |
| `policies` | version, kind, path, sha256, parent, status (`immutable`, `unverified`, `verified`, `rejected`, `promoted`), training and verification JSON |
| `training_jobs` | Per attempt: config (without the scenario lists), result, timestamps |
| `control` | Kill switch, plus each run's breaking points, analysis and verification results |

## Frontend (`frontend/src/`)

| Path | Contents |
|---|---|
| `three/RobotView.tsx` | Builds the scene from `scene_description`; `useFrame` reads a pose source each frame; push arrow; status ring; camera follows the robot |
| `three/player.ts` | Playback clock and frame lookup by time; one clock drives the side-by-side views |
| `modes/RunWorkspace.tsx` | Autopilot and Break It: run config, stage pipeline, live replay of the latest experiment, experiment grid, breaking-point table, training chart, gate checks, activity log |
| `modes/Recovery.tsx` | Synced side-by-side replays and custom comparisons via `/api/compare` |
| `modes/Playground.tsx` | WebSocket client for live physics |
| `modes/Report.tsx` | The readiness report document |
| `styles.css` | Light theme on the Recur design tokens |

Data reaches the UI by polling (`/api/system`, `/api/runs/{id}`, experiments) plus the SSE stream. The UI
never starts or orders work on its own; it only sends what the user clicks.

## Autonomy and evidence layer

| Module | Responsibility |
|---|---|
| `orchestrator/sentinel.py` | The always-on loop, started with the backend or `kestrel.py sentinel`. Every 2 s it: ingests `inbox/incidents/` files (type and size checked, moved to `inbox/processed/`); starts a run for the oldest queued incident; otherwise starts a scheduled hardening cycle when due. Bounded by one run at a time, cooldown, first-start delay and a daily cycle cap; pauses under the kill switch. Every decision is a `sentinel_decision` event |
| `intake/parser.py` | Untrusted report → `Hypothesis(line, value, quote)`. Sanitising (NFKC, control characters stripped, size cap), injection detection, offline rule extraction (units, spelled-out numbers, corrections, conflicts), optional Claude extraction with a JSON schema and quote grounding, then validation against the simulator limits |
| `intake/service.py` | `incidents` table: parse once, de-duplicate by content hash, queue for the Sentinel |
| `orchestrator/tooltrace.py` | `ToolTrace.call()` context manager wrapping every agent action, with the `Cost` meter (orchestrator-thread CPU, training process-tree CPU, simulated seconds, episodes, PPO steps, LLM tokens and $). Writes the `tool_calls` table and `traces/<run>/trace.jsonl` |
| `orchestrator/replay.py` | Re-simulates a run's recorded experiments with hash-verified policies and diffs the outcomes |
| `common/profiles.py` | Named budgets (`default`, `quick`, `demo`); still validated by `RunConfig` hard caps |
| `scripts/run_trap_pack.py` | Hostile-input harness: invariants I1–I5, optional expectations, optional simulation of each extracted condition, writes `RESULTS.md` |

Incident focus flows into the search as `reproduce` proposals that run before probing. The implicated
lines are probed first, and reproduce outcomes also update those lines' breaking-point state.

Chaos mode (`RunConfig.chaos_rate`) makes a deterministic share of experiments (by hash of experiment id)
raise on their first attempt, exercising the bounded-retry path on purpose.
