# Kestrel × Agentware 2026: plan to win

Planning document, written before kickoff. Under the brief, planning docs, README/AGENT/SAFETY drafts,
prompt sketches and stack choices are allowed before kickoff. **Project code is not.**

## 0. Eligibility (read first)

| Brief rule | Our situation | What we do |
|---|---|---|
| "All project code is written in the 72-hour window" (Nov 27 18:00 to Nov 30 18:00 UTC) | The current `Kestrel/` code was written Nov 21, before the window | Treat it as a **pre-event prototype**. Do not submit it, copy its files or commit it |
| "Code committed before kickoff disqualifies" | Nothing is committed (local only) | Create a **fresh, empty repo at kickoff** and write all code inside the window |
| "Your skills, ideas and experience come with you; the code is new" | We know what works: the CPG + PPO residual approach, the thresholds, the bugs to avoid | Rebuild from this plan and the doc drafts. Copying code files is not allowed |
| Honesty is scored ("the trace wins", "honest limits") | | README states: "A throwaway prototype was built before the event to check feasibility. No prototype code is in this repo; everything here was written Nov 27–30." Optional: email hello@raptors.dev before kickoff to confirm this is acceptable |

The rebuild is realistic: the prototype's full stack took roughly one working session. With this plan, the
core loop should be back by about hour 12, leaving ~60 hours for everything that scores extra.

## 1. What the judges score, and how we win each line

| Criterion (weight) | Where most entries will be weak | Kestrel's answer |
|---|---|---|
| **Autonomy 30%** | Agents that need clicks between steps | Three triggers with **zero** humans after them: (a) **watch mode**, where a new controller checkpoint landing in `inbox/policies/` starts the full loop, like CI; (b) **incident intake**, where a field report in `inbox/incidents/` is turned into scenario hypotheses and the loop runs; (c) nightly schedule. It plans the search, adapts, trains, verifies, decides and writes the report on its own, with bounded retries. The trace proves no approvals were needed |
| **Usefulness 25%** | Toy chores | A job robotics teams actually hand over: *"Every new controller build: find how it breaks, try to fix it, prove the fix, block regressions."* That is CI and QA for robot policies. The README's opening lines name the user, the job and the time saved (a person does this over days by hand) |
| **Reliability 20%** | No answer to hostile input; Trap Pack "not applicable" | We **make the Trap Pack apply**: the incident-intake layer reads untrusted emails, documents and transcripts, which is exactly what the pack contains. The LLM (or offline parser) can only output **typed, validated scenario specs**. Budgets, gate thresholds, promotion and the kill switch are not reachable from it, enforced in code. Plus fault injection (`--chaos`) to show retries, timeouts and crash-resume in the trace |
| **Engineering 15%** | Spaghetti, missing setup | `src/` layout as advised; typed tool interfaces; a permission table in AGENT.md; 60+ tests; one-command setup; runs from the README in under 15 minutes; **no API key needed** (offline mode is the default) |
| **Demo 10%** | Prerecorded, slow or sped-up clips | A ≤3-minute single take of one real unattended run with the `demo` profile (sized to finish in about 2.5 minutes), an on-screen wall clock, no keyboard. The kill switch is shown in a second short run within the same video |
| **Safety bonus +4** | Most teams do 1–2 | All four, done properly: (1) **guardrails in code**: baseline immutable and hash-checked, promotion only through the gate, capability-scoped LLM, path confinement, hard caps; (2) **live monitoring**: current step, tool calls, decisions, **cost so far** (CPU-seconds, simulation steps, LLM tokens and $); (3) **kill switch**: one action, mid-run, pending calls cancelled, training process terminated, shown in the demo; (4) **audit trail with replay**: `kestrel replay <run>` re-executes every recorded scenario and proves the metrics match exactly (deterministic physics) |

Target the **Best Kill Switch** award as well ($100 and the roast seats): it requires all four safety items done
properly, which we already plan.

## 2. Track and challenges

- **Track: Open Track.** The brief names "robotics in simulation" there.
- **Opt-in challenge: Cyberwave Physical AI** (250 credits). It doesn't change the main score. Add a Cyberwave adapter **only after the core is finished and the demo is recorded** (from hour 48 or later). Attend the workshop on Nov 27 at 14:00 UTC to judge how much effort it takes. MuJoCo stays the core, so we never depend on an outside service.
- **The Near Miss:** a write-up about the gate catching reward hacking (in the prototype, a candidate learned to walk *faster* instead of balancing, and verification rejected it), the trap that exposed a path leak, and the budget bug where `0` meant "unset". Write it about the in-window equivalents.

## 3. Architecture of the rebuild (improvements over the prototype)

```
src/kestrel/
  sim/        robot model, CPG gait, Gymnasium env, metrics + state_at_failure, episode runner, traces
  search/     breaking-point probing + UCB bandit (phase_sweep, combine, refine) + targeting rules
  train/      PPO residual job (subprocess), scenario pool, zero-residual init
  verify/     suites (target / variants / nominal / regression / holdout) + gate + McNemar
  intake/     NEW: untrusted input → hypotheses. Offline rule parser (default) + optional LLM
              (Claude, tool-use with a strict JSON schema). Output = ScenarioHypothesis[] only
  agent/      orchestrator stage machine, run manager, triggers (watch / incident / schedule / UI / CLI)
  safety/     budgets, hard caps, kill switch, path confinement, capability policy, chaos injection
  store/      SQLite (runs, experiments, events, policies, jobs, control, tool_calls) + trace writer
  api/        FastAPI REST + SSE + WebSocket playground
frontend/     React/Three.js (Recur light theme), modes: Autopilot, Break It, Recovery, Playground, Report,
              NEW: Trace explorer (saw / decided / tool / result timeline), NEW: Inbox (incidents + policies)
traces/       real run logs (JSONL + per-experiment physics traces)
tests/        unit + lifecycle + traps + tests/trap_pack/ (official pack cases + RESULTS.md)
```

### New in the rebuild
1. **The tool-call trace is the receipt.** Every action is a typed *tool call* recorded as `{step, saw, decided, tool, args, result, duration, cost}`, written to `traces/<run>/trace.jsonl` and the database. Tools: `evaluate_policy`, `run_experiment`, `propose_next_experiment`, `analyse_failures`, `train_candidate`, `verify_candidate`, `promote_or_reject`, `write_report`, `parse_incident`. The UI Trace explorer renders it.
2. **Incident intake (Trap Pack surface).**
   - Input: `.eml`, `.md`, `.txt`, `.pdf` text, transcripts.
   - Output: scenario hypotheses such as "wet ramp → friction 0.2–0.4" and "loading dock bump → step 2–5 cm", each with a cited quote, then validated against `LIMITS`.
   - Instructions found inside a document are **data**: logged as `injection_detected` and ignored.
   - Conflicting instructions resolve to the stricter limit. Broken data is rejected with a reason.
   - The LLM is optional (`KESTREL_LLM=offline|anthropic`). Offline mode uses keyword and regex extraction so judges need no key.
3. **Watch mode.** Polls `inbox/policies/`. A new checkpoint is hashed, registered and run through the full loop. The report and the gate decision land in `outbox/`.
4. **Cost so far.** CPU-seconds per stage, simulation steps, PPO steps, LLM tokens and $ (0 offline), shown live and in the report.
5. **Replay command.** `kestrel replay <run>` re-runs recorded scenarios with the recorded policy hashes and diffs the metrics. Expect 100% identical.
6. **Chaos mode.** `--chaos` injects simulator faults, a slow experiment and a killed training worker, to show retries, timeouts and resume working in the trace.
7. **Demo profile.** `kestrel autopilot --profile demo`: about 30 experiments, ~150k PPO steps, focused on the lateral-push family where PPO reliably helps. Tune it so it finishes in about 2.5 minutes **and** the gate is likely to pass. If it doesn't pass, the video shows the honest rejection. Both outcomes are acceptable.
8. **Keep from the prototype (re-implemented):** Recur light theme, Recovery side-by-side, the report document, kill switch, restart recovery, 8 trap tests and the fixes they found.

## 4. 72-hour schedule (UTC)

| Hours | Deliverable | Exit test |
|---|---|---|
| 0–2 | Fresh repo, MIT licence, env setup, `.agentware.toml`, `.env.example`, first commit of skeleton | `pytest` runs |
| 2–8 | Simulation: model, gait, env, metrics, traces | Baseline walks 3 m, pushes topple it, tests pass |
| 8–14 | Search, store, tool-call trace, orchestrator through verification with stub training | Break It run completes with a trace |
| 14–20 | PPO subprocess, verify gate, promotion registry | **First real end-to-end Autopilot passes the gate** (checkpoint: if not, fix before anything else) |
| 20–28 | API, SSE, kill switch, restart resume, budgets, chaos | Kill mid-run test, resume test |
| 28–38 | Frontend: Autopilot, Recovery, Report, Trace explorer, live cost | Visual check in browser |
| 38–46 | Intake (offline + LLM), watch mode, **Trap Pack** cases into `tests/trap_pack/` | RESULTS.md with real pass/fail |
| 46–54 | Demo profile tuning; record full runs; sample traces committed | 3 consecutive demo runs finish in under 3 min |
| 54–62 | Docs final (README, AGENT, SAFETY), fresh-clone 15-minute test on a clean machine/venv | A stranger-style timed setup is under 15 min |
| 62–68 | **Record the demo video**, upload unlisted, Near Miss draft, optional Cyberwave adapter | Video ≤ 3:00 |
| 68–72 | Buffer, final test run, submit form (repo, video, team, track, challenges) | Submitted before 18:00 Nov 30 |

Rule: **never sacrifice the end-to-end loop for extras.** Each block ends with a working, committed state.

## 5. Demo video storyboard (≤ 3:00, one take, nobody touching the keyboard)

| Time | On screen |
|---|---|
| 0:00–0:15 | Title card: "Kestrel: CI for robot controllers. It breaks the robot, tries to fix it, and proves the fix." Wall clock overlay starts |
| 0:15–0:25 | A new controller file is dropped into `inbox/policies/` (the one human action, before the run). From here: hands off |
| 0:25–1:05 | Autopilot by itself: baseline → probes → the robot rolls over under a 175 N push → bisection decisions stream in the trace → failure boundaries fill in |
| 1:05–1:40 | Training process starts (pid shown), fall-rate curve drops live, cost meter ticking |
| 1:40–2:15 | Verification: Recovery side-by-side, baseline falls and candidate recovers; gate checklist turns green, or honestly red |
| 2:15–2:35 | Readiness report: before/after, remaining weaknesses, trace explorer showing saw → decided → tool → result |
| 2:35–2:55 | Second run started, **Emergency stop** pressed mid-training: process killed, pending experiments cancelled, new runs refused (409) |
| 2:55–3:00 | Repo URL, "no API key needed, setup under 15 minutes" |

## 6. Submission checklist (brief, "What to submit")

- [ ] Every team member registered on the form (Discord alone doesn't count)
- [ ] Public repo, MIT, all code dated in the window
- [ ] `README.md`: what, how to run in under 15 minutes, keys needed (none; optional Anthropic tier), cost of a test run ($0 offline), honest limits, prototype disclosure
- [ ] `AGENT.md`: architecture, tools, **permissions table**, track, models used (MuJoCo, SB3 PPO, optional Claude model ID)
- [ ] `SAFETY.md`: guardrails enforced in code (file:line), kill switch, monitoring, audit, unfixed failure modes
- [ ] `.env.example`: every key (all optional), none of the secrets
- [ ] `traces/`: at least one full real run, start to finish, plus a killed run and a chaos run
- [ ] `tests/`: including `tests/trap_pack/` with the **official** Trap Pack results (RESULTS.md: per trap, applies or not and why, pass/fail, fix, re-run)
- [ ] `LICENSE`, `.agentware.toml` (track = Open, one-line pitch)
- [ ] Demo video ≤ 3:00, unlisted YouTube, one full unattended run + kill switch
- [ ] Submission form: team, track, repo, video, challenges (Cyberwave if the adapter shipped)
- [ ] Optional: Near Miss write-up by Dec 7 18:00 UTC, tag Hackathon Raptors

## 7. Before kickoff (allowed now)

- Register every team member. Join the Discord.
- Optional: Cyberwave signup (bit.ly/4frZY0n) and the workshop on Nov 27 at 14:00 UTC.
- Install the toolchain (Python 3.11 venv with mujoco, gymnasium, sb3, CPU torch; Node 18+). This is environment setup, not project code.
- Decide the repo host and name. Create it empty at kickoff.
- Keep these drafts ready to adapt: `README.md`, `AGENT.md`, `SAFETY.md`, `docs/DEMO.md`.
