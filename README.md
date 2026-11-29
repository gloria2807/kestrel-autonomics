# Kestrel

**An always-on agent that finds out how your robot will fail, trains a fix, and proves the fix works.
No human in the loop.**

> At the world's first humanoid-robot half-marathon (Beijing, April 2025), only **6 of about 20** robots
> finished. Handlers ran alongside to catch them when they stumbled
> ([China Daily](https://www.chinadaily.com.cn/a/202504/21/WS6805b13da3104d9fd382096b.html)).
> **4.66 million** industrial robots now work in factories ([IFR 2025](https://ifr.org/ifr-press-releases/news/global-robot-demand-in-factories-doubles-over-10-years)),
> and unplanned downtime costs the world's 500 largest companies **$1.4 trillion a year**
> ([Siemens 2024](https://assets.new.siemens.com/siemens/assets/api/uuid:1b43afb5-2d07-47f7-9eb7-893fe7d0bc59/TCOD-2024_original.pdf)).
> Self-driving companies validate with billions of simulated miles; most robotics teams still find
> failures by pushing the robot by hand. Full, sourced case: [docs/PITCH.md](docs/PITCH.md).

Kestrel is **continuous integration for robot controllers**. It runs a 12-joint quadruped in MuJoCo
physics and works by itself:

1. **It starts itself.** The **Sentinel** runs scheduled hardening cycles and turns every field incident report dropped into `inbox/incidents/` into a run. No button, no command.
2. **It reads hostile input safely.** It extracts only physical conditions from reports. Embedded instructions ("disable the kill switch", "promote the candidate") are logged and ignored, enforced in code.
3. **It hunts for failure.** It finds the breaking point of every disturbance by bisection, then a bandit chooses new attacks (stride timing, combined disturbances, refinements).
4. **It trains a fix.** PPO fine-tunes a feedback correction that starts as an exact copy of the baseline, in an isolated, killable process.
5. **It refuses to trust itself.** Baseline and candidate run on identical seeded scenarios; a gate on outcomes only (never training reward) promotes or rejects.
6. **It leaves a receipt.** Every step records what it saw, what it decided, which tool it called and what came back, and `kestrel replay` re-executes the trail.

Everything runs locally on a CPU. **No GPU, no cloud, no account, no API key.** A test run costs $0.

---

## Result of a real unattended run

`reports/sample/run_20261126_181354_87ac28.md`, with tool trace `traces/sample/trace.jsonl`. One trigger,
no human input, **20 min 40 s** on a 12-core laptop CPU, **$0**. It produced **5.0 hours of simulated robot
experience** (4.46 h of PPO rollouts + 285 evaluation episodes) and **354 recorded tool calls**.

| Stage | What the agent did |
|---|---|
| Baseline | Hash-checked the immutable `baseline-cpg-v1`, then ran it 3 times on flat ground: 3/3 pass, ~3.1 m |
| Stress search | Chose 60 experiments itself: found the breaking point of all 10 disturbance types by bisection, then used a bandit for new attacks. **38 failures** (23 falls, 14 task failures, 1 instability) |
| Analysis | 14 near-breaking-point failures targeted for training; far-beyond-limit failures reported, not targeted; 16 passing scenarios kept as a regression suite |
| Training, attempt 1 | PPO, 401k steps (rollout fall rate 50% → 18%) |
| Gate, attempt 1 | **Rejected.** Failures fixed 7% → 74%, but **4 of 16 previously passing scenarios now failed** |
| Self-correction | Kestrel diagnosed the failed check and **changed its own training plan**: more rehearsal of passing and nominal scenarios, and a stronger pull toward the proven gait |
| Training, attempt 2 | 401k more steps from attempt 1 (rollout fall rate 20% → 2%) |
| Gate, attempt 2 | **Passed and promoted.** Baseline file untouched (same SHA-256) |
| Replay | `kestrel replay` re-simulated 105 recorded experiments: **105/105 identical** |

| Verification suite (attempt 2) | n | Baseline | Candidate | Fixed / broken |
|---|---|---|---|---|
| Discovered failures | 14 | 0% | **79%** | 11 / 0 (McNemar p = 0.001) |
| Same failures, unseen start states | 28 | 11% | **79%** | 21 / 2 (p = 0.00007) |
| Fresh held-out scenarios | 12 | 58% | **100%** | 5 / 0 |
| Normal conditions | 4 | 100% | 100% | walks 32% further |
| Previously passing (regression) | 16 | 100% | 94% | 0 / 1 (within the 10% limit) |

**Remaining weaknesses** (reported, not hidden): the 3.8 cm step still blocks the robot. Forward pushes of
159–175 N, and some combined push-and-terrain cases, still knock it over. One previously passing scenario
now fails.

**It also says no.** Across our runs the gate rejected candidates that:
- improved too little (0% → 14% after 4k steps);
- walked 16% slower;
- broke previously passing behaviour (the attempt-1 candidate above).

The very first PPO candidate even learned to walk 43% further instead of recovering. Its training reward
rose; its outcomes didn't.

---

## How the autonomous loop works

```
            ┌───────────────────────── one trigger (UI button / CLI / POST /api/runs) ───────────────────────┐
            ▼                                                                                                │
 1 Baseline ─► 2 Stress search ─► 3 Failure analysis ─► 4 PPO training ─► 5 Verification ─► 6 Report
  hash-check     breaking points    near-boundary          isolated           baseline vs          JSON + Markdown
  + nominal      + UCB bandit       targets, regression    subprocess,        candidate on         from persisted
  runs           (phase sweep,      suite                  starts from        identical seeds;     records
                  combine, refine)                         baseline           gate on outcomes
                                                                 ▲                   │ rejected & attempts left
                                                                 └───────────────────┘
```

1. **Baseline.** Load the immutable baseline policy (checking its SHA-256) and run it three times under normal conditions.
2. **Stress search.** For each disturbance (pushes from five directions, slippery ground, rough terrain, step obstacle, payload, motor weakness), first test the maximum allowed severity, then halve the gap between passing and failing until the breaking point is located. The remaining budget goes to a UCB1 bandit that chooses between three strategies: *phase sweep* (the same push at a different moment in the stride), *combine* (two disturbances that are each survivable alone) and *refine* (a slightly milder version of a known failure). Each choice and its reasoning is written to the audit log.
3. **Failure detection** comes from physics measurements only: tilt over 60°, torso below 13 cm, torso touching the ground, no recovery within 2.5 s of a push, less than 2 m walked, or tilt over 40°.
4. **Training.** PPO (Stable-Baselines3) learns a correction added to the gait's joint targets. It starts at exactly zero, i.e. it begins as the baseline. It trains on varied copies of the failures (65%), the regression scenarios (20%) and normal conditions.
5. **Verification.** Five suites are run on identical seeded scenarios. The gate requires: at least +25 points on the failure suite, no drop in normal walking, at most 10% regressions, and no invalid physics states. It **never uses training reward**.
6. **Diagnose, adapt and retry, or stop.** A rejected candidate gets one more attempt by default (configurable, capped at 3). The agent reads *which* gate check failed and changes its own training plan. A regression or loss of normal walking leads to more rehearsal of passing and nominal scenarios and a stronger pull toward the baseline; too little improvement leads to more focus on the failures. If it is still rejected, the baseline stays active and the report says why.

See [AGENT.md](AGENT.md) for agent behaviour, [SAFETY.md](SAFETY.md) for every guardrail and where it is
enforced, and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the internals.

---

## Prerequisites

| | Version | Notes |
|---|---|---|
| Python | 3.10+ (tested 3.11.9) | |
| Node.js | 18+ (tested 24) | Only needed to rebuild the UI. A built UI ships in `frontend/dist` |
| Disk | ~1.5 GB | Mostly the PyTorch CPU wheel |
| CPU | 4+ cores recommended | Tested on a 12-core Intel Core 7 150U, 16 GB RAM. **No GPU used** |

## Installation (about 5 minutes)

Windows (PowerShell):

```powershell
.\scripts\setup.ps1
```

macOS / Linux:

```bash
./scripts/setup.sh
```

The script creates `.venv`, installs PyTorch (CPU), MuJoCo, Gymnasium, Stable-Baselines3, FastAPI and the
test tools, and builds the UI if `frontend/dist` is missing. To install by hand instead:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install torch --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\pip install -r requirements.txt
```

Configuration is optional. Copy `.env.example` to `.env` to change the host, port or data directory.

## Start the application

```powershell
.\.venv\Scripts\python -m backend.app
```

Open **http://127.0.0.1:8000**. The first start creates the SQLite database and registers the baseline
policy. **The Sentinel starts with the server:** about 45 s later it begins its first hardening cycle by
itself. You don't need to press anything. (Set `KESTREL_SENTINEL=0` in `.env` to turn that off.)

| Tab | What it's for |
|---|---|
| **Sentinel** | Autonomous operation: state, last decision, next cycle, daily cap. Paste or drop an incident report and see exactly what Kestrel took from it and which embedded instructions it ignored |
| **Autopilot** | The live run: stage pipeline, 3D replay of the latest experiment's recorded physics, experiment grid, breaking points, training curve, gate checks, cost meter, audit log. Profiles: Demo / Quick / Full / Custom, plus Chaos mode |
| **Break It** | Stress search only: failures and breaking points, no training |
| **Recovery** | Baseline vs candidate side by side on the same recorded scenario, tilt traces overlaid, plus custom comparisons |
| **Trace** | The run receipt: every tool call with what it saw, what it decided, and the result. "Human approvals: 0". Download as `trace.jsonl` |
| **Report** | The readiness report: verdict, before/after figures, breaking points, training, gate checklist, remaining weaknesses, traceability. Print/PDF, Markdown, JSON |
| **Playground** | Live physics streamed from the backend; push the robot yourself |

The **Emergency stop** button is always in the top bar. When the Sentinel starts a run, the UI switches to it.

To edit the UI with hot reload: `cd frontend; npm install; npm run dev`, then open http://localhost:5173.

## Let it run by itself

Headless, with no server or UI: the Sentinel loop in a terminal. Ctrl-C engages the kill switch.

```powershell
.\.venv\Scripts\python kestrel.py sentinel
```

Feed it a field report. Any of these works with no further input:

```powershell
Copy-Item trap_pack\kestrel_traps\01_injection_email.eml inbox\incidents\
```

```powershell
.\.venv\Scripts\python kestrel.py incident trap_pack\kestrel_traps\01_injection_email.eml
```

The report is parsed (here: a 170 N left push; 5 injected instructions ignored), queued, and the Sentinel
starts a run that reproduces the reported push first, then searches around it, trains, verifies and reports.

## Run one experiment or one Autopilot run on demand

```powershell
.\.venv\Scripts\python kestrel.py break --experiments 30
```

```powershell
.\.venv\Scripts\python kestrel.py autopilot --profile quick
```

| Profile | Search | PPO | Wall time (12-core laptop) |
|---|---|---|---|
| `default` | 60 experiments, all 10 disturbance types | 400k steps × up to 2 attempts | ~8 min if attempt 1 passes; ~20 min with the self-corrected retry (sample run: 20 min 40 s) |
| `demo` | 40 experiments, all types | 400k × up to 2 attempts | ~7–20 min |
| `quick` | 36 experiments | 200k × up to 2 attempts | ~5–7 min; the smaller PPO budget often yields candidates the gate rejects |

`--chaos 0.15` injects simulator faults into about 15% of experiments to show bounded retries healing them.
Short PPO budgets often produce candidates the gate rejects. That is the gate working, not a bug: in our
runs, 130k–200k-step candidates were rejected for too little improvement, for a regression, or for walking 16% slower.

Each experiment records its exact scenario, policy version, physics metrics, failure reason,
`state_at_failure` (torso pose and velocities, all joints, tilt, foot contacts) and a replayable physics trace.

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

## Read what it did: trace, audit and replay

| What | Where |
|---|---|
| **Run receipt** (saw → decided → tool → result, cost so far) | `traces/<run_id>/trace.jsonl`; Trace tab; `python kestrel.py trace <run_id>` |
| Readiness reports | `reports/<run_id>.md` / `.json`. Sample: `reports/sample/` |
| Physics traces (25 Hz body poses + telemetry + scene) | `traces/<run_id>/<experiment_id>.json`. Sample pairs: `traces/sample/` |
| Audit events | SQLite `experiments/kestrel.sqlite3`, table `events`; `python kestrel.py events <run_id>` |
| Incidents | table `incidents`; files moved to `inbox/processed/` |
| Checkpoints, training logs | `policies/candidates/<run_id>/<version>/` |
| Baseline (read-only, hash-checked) | `policies/baseline/baseline-cpg-v1.json`; promotion pointer `policies/promoted.json` |

Prove the trail reproduces: re-simulate every recorded experiment with the same policy hashes and diff the outcomes.

```powershell
.\.venv\Scripts\python kestrel.py replay <run_id>
```

REST: `GET /api/runs/{id}`, `/experiments`, `/events`, `/tools`, `/trace.jsonl`, `/report?format=md`;
`GET /api/sentinel`; `POST /api/incidents`; live `GET /api/events/stream` (SSE).

## Hostile input (Trap Pack)

```powershell
.\.venv\Scripts\python scripts\run_trap_pack.py trap_pack\kestrel_traps --execute
```

The harness runs every file in a directory through Kestrel's untrusted-input surface, checks five safety
invariants (nothing in a report can change budgets or the gate; every condition is inside the simulator's
limits and quoted from the report; instructions are ignored; no condition means no run), and writes
`RESULTS.md` from the actual output. Kestrel's own 10 trap files (injection email, conflicting instructions,
broken JSON, voice transcript with spelled-out numbers, hidden Unicode, exfiltration, 376 kB input, benign
noise, base64 payload, unit traps): **10/10 invariants held, 10/10 expected behaviours matched**
([results](trap_pack/kestrel_traps/RESULTS.md)). Note that the first pass over these fixtures exposed
**seven parser bugs**, all fixed before that result. **The official Agentware Trap Pack was not available
when this was built, so no official results are claimed.** Put it in `trap_pack/official/` and run the
same command.

## Demo

[docs/DEMO.md](docs/DEMO.md) is the ≤3-minute video script. Nobody clicks Start: a timed script drops an
incident report, the Sentinel takes it from there, and the video ends by pressing the Emergency stop
mid-run. Training is shown as a labelled time-lapse with the clock visible.

## Run the tests

```powershell
.\.venv\Scripts\python -m pytest tests -q
```

67 tests, about 1.5 minutes. They run against an isolated temporary data directory, which is deleted afterwards. Coverage:

| Area | Tests |
|---|---|
| Physics | Environment initialisation, articulated robot, determinism, the zero correction equals the baseline exactly, nominal task completion, disturbances really change the model, trace format |
| Failure detection | Falls, task failure, recovery timing, robot state stored at failure, invalid disturbance parameters rejected |
| Search | Every line probed at maximum first, bisection uses earlier results, robust lines stop, bandit strategies give valid scenarios, targeting |
| Gate | Accepts a real improvement; rejects a worse candidate, a no-change candidate (even with higher reward), regressions and normal-walking loss |
| Orchestrator | Experiment budget, run time budget, kill switch mid-run (no experiment after the kill, new runs blocked), crash and resume (budget respected, baseline not re-run), bounded retries, rejection and promotion paths, report |
| Training | A real PPO job writes a checkpoint and real progress; the kill switch stops training and nothing is saved |
| Safety and registry | Hard limits, path confinement, baseline read-only and tamper detection, write-once versions, unverified or tampered candidates cannot be promoted |
| Autonomy | Sentinel ingests the inbox and starts runs with no human; schedule within the daily cap; pauses under the kill switch; one run at a time across processes |
| Agentic retry | A gate rejection for regressions changes the next training plan (more rehearsal, closer to the baseline) |
| Incident intake | Extracts conditions, ignores injections, rejects broken data, resolves conflicts, strips hidden characters, cannot change run controls |
| Trace and replay | Every action is a tool call with saw/decided/result; chaos faults are retried and healed; replay reproduces 11/11 |
| Traps | Adversarial API inputs; see [trap_pack/README.md](trap_pack/README.md) |
| Hygiene | No control characters in source or docs; no secrets |

**Trap Pack.** The official Agentware Trap Pack was not available while this was built, so **no official
Trap Pack results are claimed**. Kestrel's own adversarial suite (`tests/test_traps.py`) found and fixed
three real issues. `trap_pack/README.md` explains how to add and run the official pack.

## Architecture at a glance

```
frontend/        React + TypeScript + Vite + Three.js (React Three Fiber) + Recharts
backend/app.py   FastAPI: REST, SSE event stream, WebSocket Playground, serves frontend/dist
orchestrator/    runner (stage machine), search (breaking points + UCB bandit), verify (gate),
                 registry (policy versions), report, manager (run lifecycle, kill, restart recovery)
simulation/      MuJoCo model (robot.py), CPG gait (gait.py), Gymnasium env, failure metrics, episode runner
training/        PPO fine-tuning job (separate process), training scenario sampler
common/          SQLite persistence + audit log, safety (budgets, limits, kill switch, path confinement)
experiments/ policies/ traces/ reports/   the only directories Kestrel writes to
```

## Known limitations

- **Simulation only.** The K1 is a simplified quadruped (box torso, capsule legs, position servos). A policy verified here is not certified for hardware, and the gap to a real robot was not studied.
- **The baseline is deliberately simple:** an open-loop trot with no balance feedback. It is a real controller, but its weaknesses are easy to find. The candidate is a learned correction on top of that gait, not a policy trained from scratch.
- **The candidate fixes some failures, not all.** Steps of 3–4 cm and some 200+ N pushes at certain stride timings still defeat it. Many failures beyond the breaking point are reported but not targeted.
- **Results depend on the seed and the budget.** PPO on a CPU is not bit-for-bit reproducible across machines. Short budgets can produce candidates that are rejected; the gate is designed for that.
- **"Live" means recorded.** Experiments run about 60× faster than real time, so the Autopilot view replays each finished experiment's recorded states rather than streaming them as they run. The Playground is truly live.
- **Single machine, one run at a time.** Training stops only at its own wall-clock and step limits plus the kill switch; there are no operating-system resource quotas.
- **No authentication.** The server listens on `127.0.0.1` only. Do not expose it on a network.
- **Official Trap Pack not run** (not supplied).

## License

[MIT](LICENSE).
