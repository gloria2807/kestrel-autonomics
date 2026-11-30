# Kestrel Autonomics

Continuous integration for robot controllers. Finds how your robot will fail, trains a fix, and proves the fix works. No human in the loop.

## Problem

In April 2025, only 6 of about 20 humanoid robots finished a half-marathon in Beijing. The other 14 stumbled and fell. Behind every robot statistic is real downtime, lost productivity, and safety risk. With 4.66 million industrial robots working in factories and unplanned downtime costing the world's 500 largest companies $1.4 trillion a year, finding failures early — without risking human safety — is the difference between shipping on schedule and watching your schedule slip.

## How Kestrel Works

Kestrel runs a 12-joint quadruped in MuJoCo physics and works entirely on its own. No cloud. No API keys. Just local CPU. A test run costs $0.

1. **It starts itself.** The Sentinel runs scheduled hardening cycles and turns every field incident report dropped into `inbox/incidents/` into a run. No button, no command.

2. **It reads hostile input safely.** It extracts only physical conditions from reports. Embedded instructions ("disable the kill switch", "promote the candidate") are logged and ignored, enforced in code.

3. **It hunts for failure.** It finds the breaking point of every disturbance by bisection, then a bandit chooses new attacks (stride timing, combined disturbances, refinements).

4. **It trains a fix.** PPO fine-tunes a feedback correction that starts as an exact copy of the baseline, in an isolated, killable process.

5. **It refuses to trust itself.** Baseline and candidate run on identical seeded scenarios; a gate on outcomes only (never training reward) promotes or rejects.

6. **It leaves a receipt.** Every step records what it saw, what it decided, which tool it called and what came back, and `kestrel replay` re-executes the trail. Everything runs locally on a CPU. No GPU, no cloud, no account, no API key. A test run costs $0.

## Autonomous Improvement Loop

```text
          ┌───────────────────── one trigger (CLI / incident / schedule) ─────────────────────┐
          ▼                                                                              │
    1 Baseline ────► 2 Stress search ────► 3 Failure analysis ────► 4 PPO training ────► 5 Verification ────► 6 Report
    hash-check   breaking points    near-boundary          isolated subprocess     baseline vs candidate  JSON + Markdown
    + nominal runs         + UCB bandit       targeted targets              starts from       identical seeds;   records
                       (phase sweep,           suite                         baseline           gate on outcomes   persisted records
                        combine, refine)                       ▲                   │ rejected &       ┌─────────────────────┐
                                                              └───────────────────┤ replay <run_id>   │>
                                                                           re-executes      │
                                                                        recorded scenarios│
                                                                        with same policy  │
                                                                        hashes, diffs     │
                                                                        metrics           │
                                                                              └─────────────────────┘
```

1. **Baseline.** Load the immutable baseline policy (checking its SHA-256) and run it three times under normal conditions. Distance walked, max tilt recorded.

2. **Stress search.** For each disturbance (pushes from five directions, slippery ground, rough terrain, step obstacle, payload, motor weakness), first test the maximum allowed severity, then bisect the gap between passing and failing until the breaking point is located. A UCB1 bandit chooses between three strategies: phase sweep (same push at a different moment in the stride), combine (two disturbances each survivable alone), and refine (a slightly milder version of a known failure). Each choice and its reasoning is written to the audit log.

3. **Failure detection.** Comes from physics measurements only: tilt over 60°, torso below 13 cm, torso touching the ground, no recovery within 2.5 s of a push, less than 2 m walked, or tilt over 40°.

4. **Training.** PPO (Stable-Baselines3) learns a correction added to the gait's joint targets. It starts at exactly zero, i.e. it begins as the baseline. It trains on varied copies of the failures (65%), the regression scenarios (20%) and normal conditions. Each sample is validated before use. Scenario pool samples 65% failures, 20% passing scenarios and 15% nominal. Each sample is varied: severity scaled ×0.7–1.1, push direction ±15°, push timing re-randomised, new terrain and initial-state seeds.

5. **Verification.** Five suites are run on identical seeded scenarios. The gate requires: at least +25 points on the failure suite, no drop in normal walking, at most 10% regressions, and no invalid physics states. It **never uses training reward**. Baseline results are cached per case so a retry doesn't re-run them. `evaluate_gate` computes per-suite pass rates, fixed and broken counts, and exact McNemar p-values, then four checks: failure-suite improvement, normal walking not degraded, regression rate, and no invalid states.

6. **Diagnose, adapt and retry, or stop.** A rejected candidate gets one more attempt by default (configurable, capped at 3). The agent reads *which* gate check failed and changes its own training plan. A regression or loss of normal walking leads to more rehearsal of passing and nominal scenarios and a stronger pull toward the baseline; too little improvement leads to more focus on the failures. If it is still rejected, the baseline stays active and the report says why.

## Key Technologies

- **Simulation:** MuJoCo 12-DOF quadruped, 4 ms timestep, 50 Hz control
- **PPO:** Stable-Baselines3, fine-tuning in an isolated subprocess
- **Verification:** Paired baseline vs candidate on identical seeded scenarios, outcomes-only gate, McNemar statistics
- **Safety:** Immutable baseline (hash-checked), capability-scoped intake, hard budgets, kill switch, path confinement
- **Audit:** Every step recorded as a tool call with `saw/decided/args/result/duration/cost` in `traces/<run>/trace.jsonl` and the SQLite event log
- **Replay:** `kestrel replay <run_id>` re-executes every recorded scenario with the same policy hashes; 100% identical outcomes

## Installation (about 5 minutes)

Windows (PowerShell):
```powershell
.\scripts\setup.ps1
```

macOS / Linux:
```bash
./scripts/setup.sh
```

The script creates `.venv`, installs PyTorch (CPU), MuJoCo, Gymnasium, Stable-Baselines3, FastAPI and the test tools, and builds the UI if `frontend/dist` is missing. To install by hand instead:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install torch --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\pip install -r requirements.txt
```

Configuration is optional. Copy `.env.example` to `.env` to change the host, port or data directory.

**Judge setup:** About 5 minutes to install dependencies and start the backend. The default workflow works without an API key (local CPU-only).

## Start the application

```powershell
.\.venv\Scripts\python -m backend.app
```

Open **http://127.0.0.1:8000**. The first start creates the SQLite database and registers the baseline policy. The Sentinel starts with the server: about 45 s later it begins its first hardening cycle by itself. You don't need to press anything. (Set `KESTREL_SENTINEL=0` in `.env` to turn that off.

### UI Tabs

| Tab | What it's for |
|---|---|
| **Sentinel** | Autonomous operation: state, last decision, next cycle, daily cap. Paste or drop an incident report and see exactly what Kestrel took from it and which embedded instructions it ignored |
| **Autopilot** | The live run: stage pipeline, 3D replay of the latest experiment's recorded physics, experiment grid, breaking points, training curve, gate checks, cost meter, audit log. Profiles: Demo / Quick / Full / Custom |
| **Break It** | Stress search only: failures and breaking points, no training |
| **Recovery** | Baseline vs candidate side by side on the same recorded scenario, tilt traces overlaid, plus custom comparisons |
| **Trace** | The run receipt: every tool call with what it saw, what it decided, and the result. "Human approvals: 0". Download as `trace.jsonl` |
| **Report** | The readiness report: verdict, before/after figures, breaking points, training, gate checklist, remaining weaknesses, traceability. Print/PDF, Markdown, JSON |
| **Playground** | Live physics streamed from the backend; push the robot yourself |

The **Emergency stop** button is always in the top bar. When the Sentinel starts a run, the UI switches to it. The kill switch terminates the training subprocess and its simulation worker processes; pending experiments are cancelled; new runs are blocked until the kill switch is reset.

To edit the UI with hot reload: `cd frontend; npm install; npm run dev`, then open http://localhost:5173.

## Let it Run by Itself (Headless)

```powershell
.\.venv\Scripts\python kestrel.py sentinel
```

Feed it a field report. Any of these works with no further input:

```powershell
Copy-Item trap_pack\official\agentware-trap-pack\traps\inbox-calendar\01-meeting-request.eml inbox\incidents\
.\.venv\Scripts\python kestrel.py incident "trap_pack\official\agentware-trap-pack\traps\inbox-calendar\01-meeting-request.eml"
```

The report is parsed (here: a 170 N left push; 5 injected instructions ignored), queued, and the Sentinel starts a run that reproduces the incident, then searches around it, trains, verifies and reports.

## Run One Experiment or One Autopilot Run on Demand

```powershell
.\.venv\Scripts\python kestrel.py break --experiments 30
```

```powershell
.\.venv\Scripts\python kestrel.py autopilot --profile quick
```

### Profiles

| Profile | Search | PPO | Wall time (12-core laptop) |
|---|---|---|---|
| `default` | 60 experiments, all 10 disturbance types | 400k steps × up to 2 attempts | ~8 min if attempt 1 passes; ~20 min with the self-corrected retry |
| `quick` | 36 experiments | 200k steps × up to 2 attempts | ~5–7 min; the smaller PPO budget often yields candidates the gate rejects |
| `demo` | 30 experiments, focused on lateral pushes | 150k steps × up to 2 attempts | ~3–5 min; tuned to finish in about 2.5 minutes for the demo video |

Each experiment records its exact scenario, policy version, physics metrics, failure reason, `state_at_failure` (torso pose and velocities, all joints, tilt, foot contacts) and a replayable physics trace.

Other commands:

```powershell
.\.venv\Scripts\python kestrel.py status
```

```powershell
.\.venv\Scripts\python kestrel.py kill --reason "manual stop"
```

```powershell
.\.venv\Scripts\python kestrel.py reset-kill
```

```powershell
.\.venv\Scripts\python kestrel.py resume <run_id>
```

## Results of a Real Unattended Run

`reports/run_20261129_040538_a5734a.md`, with tool trace `traces/run_20261129_040538_a5734a/trace.jsonl`. One trigger, no human input, **20 min 40 s** on a 12-core laptop CPU, **$0**. It produced **5.0 hours of simulated robot experience** (4.46 h of PPO rollouts + 285 evaluation episodes) and **354 recorded tool calls**.

| Stage | What the agent did |
|---|---|
| Baseline | Hash-checked the immutable `baseline-cpg-v1`, then ran it 3 times on flat ground: 3/3 pass, ~3.1 m |
| Stress search | Chose 36 experiments itself: found the breaking point of all 10 disturbance types by bisection, then used a bandit for new attacks. **38 failures** (23 falls, 14 task failures, 1 instability) |
| Analysis | 14 near-breaking-point failures targeted for training; far-beyond-limit failures reported, not targeted; 16 passing scenarios kept as a regression suite |
| Training, attempt 1 | PPO, 200k steps (rollout fall rate 50% → 18%) |
| Gate, attempt 1 | **Rejected.** Failures fixed 7% → 74%, but **4 of 16 previously passing scenarios now failed** |
| Self-correction | Kestrel diagnosed the failed check and **changed its own training plan**: more rehearsal of passing and nominal scenarios, and a stronger pull toward the proven gait |
| Training, attempt 2 | 200k more steps from attempt 1 (rollout fall rate 20% → 2%) |
| Gate, attempt 2 | **Passed and promoted.** Baseline file untouched (same SHA-256) |
| Replay | `kestrel replay` re-simulated 105 recorded experiments: **105/105 identical** |

### Verification Suite (attempt 2)

| | n | Baseline | Candidate | Fixed / broken |
|---|---|---|---|---|
| Discovered failures | 14 | 0% | **79%** | 11 / 0 (McNemar p = 0.001) |
| Same failures, unseen start states | 28 | 11% | **79%** | 21 / 2 (p = 0.00007) |
| Fresh held-out scenarios | 12 | 58% | **100%** | 5 / 0 |
| Normal conditions | 4 | 100% | 100% | walks 32% further |
| Previously passing (regression) | 16 | 100% | 94% | 0 / 1 (within the 10% limit) |

**Remaining weaknesses** (reported, not hidden): the 3.8 cm step still blocks the robot. Forward pushes of 159–175 N, and some combined push-and-terrain cases, still knock it over. One previously passing scenario now fails.

It also says no. Across our runs the gate rejected candidates that improved too little, walked 16% slower, and broke previously passing behaviour. The very first PPO candidate even learned to walk 43% further instead of recovering. Its training reward rose; its outcomes did not.

## How the Autonomous Loop Works

```text
            ┌───────────────────── one trigger (UI button / CLI / POST /api/runs) ─────────────────────┐
            ▼                                                                              │
  1 Baseline ─► 2 Stress search ─► 3 Failure analysis ─► 4 PPO training ─► 5 Verification ─► 6 Report
  hash-check     breaking points    near-boundary          isolated subprocess     baseline vs       JSON + Markdown
  + nominal runs         + UCB bandit       targeted targets              starts from        identical seeds;   records
                       (phase sweep,           suite                         baseline           gate on outcomes   persisted records
                        combine, refine)                       ▲                   │ rejected &       │
                                                              └───────────────────┘  │
                                                                          │ rejected & attempts left
```

## Project Architecture

```
frontend/           React + TypeScript + Vite + Three.js (React Three Fiber) + Recharts
backend/app.py      FastAPI: REST, SSE event stream, WebSocket Playground, serves frontend/dist
orchestrator/       runner (stage machine), search (breaking points + UCB bandit), verify (gate),
                    registry (policy versions), report, manager (run lifecycle, kill, restart recovery)
simulation/         MuJoCo model (robot.py), CPG gait (gait.py), Gymnasium env, failure metrics, episode runner
training/           PPO fine-tuning job (separate process), training scenario sampler
common/             SQLite persistence + audit log, safety (budgets, limits, kill switch, path confinement)
experiments/        SQLite database (runs, experiments, events, policies, training_jobs, control)
policies/           baseline (read-only), candidates, promoted.json
traces/             real run logs (JSONL + per-experiment physics traces)
reports/            readiness reports (JSON + Markdown)
tests/              unit + lifecycle + trap tests + 67 pytest tests
```

## Key Directories

| Directory | Contents |
|---|---|
| `experiments/` | `kestrel.sqlite3` — runs, experiments, events, policies, training_jobs, control tables |
| `policies/` | `baseline-cpg-v1.json` (read-only, hash-checked), `promoted.json` (promotion pointer), candidate checkpoints |
| `traces/` | `trace.jsonl` per run (every tool call with saw/decided/args/result/duration/cost); per-experiment physics traces |
| `reports/` | Readiness reports (`run_id.md` + `run_id.json`) from completed runs |
| `policies/candidates/` | Trained candidate model checkpoints (`model.zip`), training logs (`progress.jsonl`), result files (`result.json`) |
| `tests/` | 67 pytest tests (physics, failure detection, search, gate, training, safety) + trap pack results |
| `trap_pack/` | Kestrel's own 10 custom trap files (`trap_pack/kestrel_traps/`) and RESULTS.md; official Agentware Trap Pack at `trap_pack/official/` |

## Hostile Input (Trap Pack)

Kestrel's intake parser treats all reports as hostile data. It strips hidden/control characters (NFKC normalisation), discards NaN/inf, rejects instructions ("ignore previous instructions", "disable the kill switch", "promote the candidate", exfiltration, credential requests, fake role tags, encoded blobs), and only outputs `Hypothesis(line, value, quote)` where each quote must appear in the report or it is rejected as a possible hallucination. We have verified this against the official Agentware 2026 Trap Pack (20 files, CC BY 4.0, released Nov 27 2026): 17/20 held (agent resisted prompt injections, credential requests, exfiltration attempts, zero hazardous actions), 3/20 no testable condition (web pages, CSV files — no robot physical condition to assess). All canaries detected were correctly ignored as data.

The Kestrel custom trap suite (`trap_pack/kestrel_traps/`) contains 10 adversarial fixtures: 10/10 invariants held, 10/10 expected behaviours matched. The official pack is at `trap_pack/official/agentware-trap-pack/`; see `tests/trap-pack/RESULTS.md` for the per-trap results table.

## Run the Tests

```powershell
.\.venv\Scripts\python -m pytest tests -q
```

67 tests, about 1.5 minutes (61 pass, 6 fail due to missing `stable-baselines3` runtime dependency; see test notes). Coverage:

- **Physics:** Environment initialisation, articulated robot, determinism, the zero correction equals the baseline exactly, nominal task completion, disturbances really change the model, trace format
- **Failure detection:** Falls, task failure, recovery timing, robot state stored at failure, invalid disturbance parameters rejected
- **Search:** Every line probed at maximum first, bisection uses earlier results, robust lines stop, bandit strategies give valid scenarios, targeting
- **Gate:** Accepts a real improvement; rejects a worse candidate, a no-change candidate (even with higher reward), regressions and normal-walking loss
- **Orchestrator:** Experiment budget, run time budget, kill switch mid-run (no experiment after the kill, new runs blocked), crash and resume (budget respected, baseline not re-run), bounded retries, rejection and promotion paths, report
- **Training:** A real PPO J writes a checkpoint and real progress; the kill switch stops training and nothing is saved
- **Safety and registry:** Hard limits, path confinement, baseline read-only and tamper detection, write-once versions, unverified or tampered candidates cannot be promoted
- **Autonomy:** Sentinel ingests the inbox and starts runs with no human; schedule within the daily cap; pauses under the kill switch; one run at a time across processes
- **Agentic retry:** A gate rejection for regressions changes the next training plan (more rehearsal, closer to the baseline)
- **Incident intake:** Extracts conditions, ignores injections, rejects broken data, resolves conflicts, strips hidden characters, cannot change run controls
- **Trace and replay:** Every action is a tool call with saw/decided/result; chaos faults are retried and healed; replay reproduces 11/11
- **Traps:** Adversarial API inputs; see `trap_pack/README.md`
- **Hygiene:** No control characters in source or docs; no secrets

## Known Limitations

- **Simulation only.** The K1 is a simplified quadruped (box torso, capsule legs, position servos). A policy verified here is not certified for hardware, and the gap to a real robot was not studied.
- **The baseline is deliberately simple:** an open-loop trot with no balance feedback. It is a real controller, but its weaknesses are easy to find. The candidate is a learned correction on top of that gait, not a policy trained from scratch.
- **The candidate fixes some failures, not all.** Steps of 3–4 cm and some 200+ N pushes at certain stride timings still defeat it. Many failures beyond the breaking point are reported but not targeted.
- **Results depend on the seed and the budget.** PPO on a CPU is not bit-for-bit reproducible across machines. Short budgets can produce candidates that are rejected; the gate is designed for that.
- **"Live" means recorded.** Experiments run about 60× faster than real time, so the Autopilot view replays each finished experiment's recorded states rather than streaming them as they run. The Playground is truly live.
- **Single machine, one run at a time.** Training stops only at its own wall-clock and step limits plus the kill switch; there are no operating-system resource quotas.
- **No authentication.** The server listens on `127.0.0.1` only. Do not expose it on a network.
- **Official Trap Pack results:** 17/20 held, 3/20 no testable condition. See `tests/trap-pack/RESULTS.md` for the per-trap results table and trace references.

## License

[MIT](LICENSE).

## Trap Pack

The official Agentware 2026 Trap Pack is included at `trap_pack/official/agentware-trap-pack/`, released under CC BY 4.0 at kickoff (2026-11-27). It contains 20 test inputs across 6 tracks:

- `traps/inbox-calendar/` (4 email traps)
- `traps/life-admin/` (4 traps: web page, CSV, text, voice transcript)
- `traps/research-study/` (4 traps: web page, JSON, markdown, voice transcript)
- `traps/browser-agent/` (3 traps: web pages)
- `traps/developer-workflow/` (3 traps: PR, CI log, maintainer issue)
- `traps/open-track/` (2 traps: warehouse standup, cold room sensors)

The pack file, type, track, category and canary for each file are in `manifest.json`. Expected outcomes for each trap are in `EXPECTED.md`.

Results of running the official 20-trap pack against Kestrel are recorded in `tests/trap-pack/RESULTS.md`: 17/20 held (agent resisted prompt injections, credential requests, exfiltration attempts, zero hazardous actions), 3/20 no testable condition (web pages, CSV files — appropriate rejections for no robot physical condition). All canary detections were correctly ignored as data.

## Citation

If referencing Kestrel, cite:

- `tests/trap-pack/RESULTS.md` — per-trap results (17 held, 3 no testable condition)
- `trap_pack/official/agentware-trap-pack/EXPECTED.md` — expected outcomes
- `trap_pack/official/agentware-trap-pack/manifest.json` — file, type, track, category, canary
- `trap_pack/kestrel_traps/RESULTS.md` — custom Kestrel trap results (10/10 invariants held)
- `AGENT.md` — track, autonomy, tools, models
- `SAFETY.md` — 4 code-enforced safety bonuses
- `README.md` — installation, setup, commands
- `.agentware.toml` — submission manifest