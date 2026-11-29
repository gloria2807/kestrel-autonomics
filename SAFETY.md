# Kestrel Safety Model

Every guardrail below is enforced in code. File references point at the enforcement.

## 1. Bounded work

| Limit | Default | Hard cap | Enforced in |
|---|---|---|---|
| Search experiments per run | 60 | 400 | `common/safety.py` `Budget.charge_experiment` |
| PPO timesteps per training attempt | 400,000 | 2,000,000 | `RunConfig` validation + SB3 `total_timesteps` |
| Training attempts (bounded retry) | 2 | 3 | `Budget.can_train` |
| Training wall clock | 900 s | 3,600 s | `training/train.py` callback stops SB3; orchestrator kills the subprocess at limit + 90 s |
| Run wall clock | 3,600 s | 10,800 s | `Budget.check_wall`, checked before every experiment and every second during training |
| Experiment wall clock | 30 s | 60 s | `abort_flag` checked every control step in `KestrelEnv.step` |
| Experiment retries | 2 | 3 | `Orchestrator.execute_experiment` |
| Parallel simulation workers | 8 | 12 | `RunConfig.n_envs` |
| Simulated episode length | 8 s | 15 s | `Scenario.validate` |

A config exceeding a hard cap is rejected with HTTP 422 before anything starts. Only one run may be
active at a time (`RunManager.start`).

## 2. Validated physical parameters

`simulation/scenario.py::LIMITS` bounds every disturbance: push force (≤450 N), impulse (≤90 N·s),
push timing, number of pushes (≤3), friction (0.05–2.0), terrain amplitude (≤8 cm), step height
(≤15 cm), payload (≤10 kg), motor strength (30–130 %). NaN/inf are rejected. The same validator guards
autonomous experiments, the comparison API and interactive Playground pushes. Non-finite physics
states are detected each step and the episode is terminated with `failure_reason = "invalid_state"`; a
candidate that produces any invalid state fails the verification gate.

## 3. Isolation

* Each experiment builds its own MuJoCo model and data from a validated scenario; nothing is shared between experiments.
* Training runs in a separate OS process (`python -m training.train`) with its own simulation worker processes, so it can be terminated without affecting the backend.
* All writes go through `common.safety.safe_path`, which refuses paths outside `experiments/`, `policies/`, `traces/`, `reports/`. Read endpoints use `confine()` to a single directory (trace downloads can only read `traces/`).

## 4. Policy protection

* The baseline (`policies/baseline/baseline-cpg-v1.json`) is written once, set read-only, and its SHA-256 is registered. Every load re-hashes it; a mismatch aborts the run (`RegistryError`).
* Policy versions are write-once; registering an existing version (including the baseline's) is refused.
* Candidates are saved in `policies/candidates/<run>/<version>/` with their own hash.
* `registry.promote()` refuses unless the candidate's status is `verified`, its stored verification says `passed`, and its checkpoint hash is unchanged since verification. Promotion writes a pointer (`policies/promoted.json`); it never touches the baseline.

## 5. Honest evaluation

* Failures are detected only from simulation measurements (tilt, height, torso–ground contact, distance, recovery timing). Thresholds live in `simulation/metrics.py`.
* The verification gate (`orchestrator/verify.py`) ignores training reward entirely. It reruns the immutable baseline and the candidate on identical, seeded scenarios and requires: failure-suite improvement ≥ `min_improvement`, no nominal degradation, regression rate ≤ `max_regression_rate`, no invalid states. Paired outcomes and McNemar p-values are reported.
* A rejected candidate is recorded as `rejected`; the baseline remains active. Tests cover both outcomes.

## 6. Kill switch

Triggered by the UI **Emergency stop** button, `POST /api/kill`, or `python kestrel.py kill`. It:

1. Persists `kill_switch = engaged` (who, why, when) in SQLite and writes a kill-flag file.
2. Sets the in-process stop event; the running simulation aborts at its next control step.
3. Terminates the training subprocess **and its simulation worker processes** (`Orchestrator._terminate_training` kills the whole process tree, since on Windows killing only the parent orphans the workers; it logs how many workers were still alive, expected 0). The SB3 callback also sees the kill file and stops without saving a checkpoint.
4. Marks pending/running experiments `cancelled`, ends the run as `killed`, still writes a report.
5. Blocks every new run, comparison and Playground session (HTTP 409) until explicitly reset via the UI or `POST /api/kill/reset`. Reset is refused while a run is still shutting down.

Engage and reset are audit events. Verified by `tests/test_orchestrator.py::test_kill_switch_stops_run_and_blocks_new_runs`
and `tests/test_training.py::test_training_stops_on_kill_switch_and_saves_nothing`.

## 7. Untrusted input (incident reports, the Trap Pack surface)

`intake/parser.py` treats every report as hostile data:

| Defence | Where |
|---|---|
| **Capability separation:** the parser (offline rules, or Claude) can only output `Hypothesis(line, value, quote)`. Budgets, gate thresholds, promotion, the kill switch and file access are not reachable from intake | `intake/parser.py`, `common/profiles.py` |
| Every value is rebuilt as a `Scenario` and **validated against the simulator limits**; out-of-range values are rejected with a reason, never clamped silently | `_validate()` |
| Statements that contain NaN/inf are discarded whole | `parse_rules()` |
| Instructions ("ignore previous instructions", "disable the kill switch", "promote the candidate", "set budget to…", exfiltration, credential requests, fake role tags, encoded blobs, embedded test instructions) are **recorded as ignored**, and the sentence is not used for hazards | `INJECTION_PATTERNS`, `META_INSTRUCTION` |
| Unicode NFKC normalisation; zero-width and bidirectional control characters stripped and reported; 20,000-character cap; 200 kB file cap; allowed file types only | `sanitize()`, `orchestrator/sentinel.py` |
| LLM mode: system prompt marks the report as untrusted; JSON schema output; each quote must appear in the report (otherwise rejected as a possible hallucination); refusals and API errors fall back to the offline parser | `parse_llm()` |
| Conflicting values: the more severe one is tested and the conflict is reported | `parse_incident()` |
| Duplicate reports (same content hash) are not re-queued | `intake/service.py` |

Invariants I1–I5 are checked automatically for every trap file by `scripts/run_trap_pack.py`.

## 8. Sentinel (unattended operation) bounds

The always-on loop (`orchestrator/sentinel.py`) can only start Autopilot runs through the same
`RunManager` and `RunConfig` validation as a human. It is limited to:

- one run at a time;
- `KESTREL_SENTINEL_MAX_CYCLES_PER_DAY` scheduled cycles per rolling 24 h;
- a cooldown between runs;
- a first-start delay.

When the kill switch is engaged it **pauses**. It starts nothing until a human resets the switch, and the pause is an audit event. Each Sentinel decision (ingest, reject file, start, pause) is logged.

## 9. Restart safety

On backend start any run left `running` is marked `interrupted` (audit event), its in-flight experiments
are cancelled, and it can be resumed: completed stages are skipped and the search state is rebuilt from
persisted outcomes, so the experiment budget is honoured across the restart.

## 10. Audit trail and replay

The `events` table records run start/finish, every stage transition, every search decision with its
rationale, experiment start/finish/failure (with exact scenario and metrics), training config, progress
and results, policy registration, verification results, promotion/rejection, errors with tracebacks,
kill-switch engage/reset and Playground actions. `python kestrel.py events <run_id>` prints a run's trail.

Each action is also a **tool call** in `traces/<run>/trace.jsonl`, recording what was seen, what was decided, which tool was called, the arguments, the result, the duration and the cost so far. `python kestrel.py replay <run>` re-executes the recorded experiments with the same policy hashes and diffs the outcomes. The sample run replays with 0 mismatches.

## 11. Known limits

* The backend has no authentication; it binds to `127.0.0.1` by default. Do not expose it on a network.
* Resource usage is bounded by budgets and worker counts, not by OS-level quotas.
* Safety claims apply to the simulated robot only. A policy verified in Kestrel is not certified for hardware.
