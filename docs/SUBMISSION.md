# Submission kit: Agentware 2026

> **Eligibility:** this workspace is a **pre-event prototype**, built before kickoff to explore the
> design. Under the brief, project code must be written in the 72-hour window (Nov 27 18:00 – Nov 30
> 18:00 UTC) and code committed before kickoff disqualifies. Submit a fresh repository written in the
> window, following [AGENTWARE_PLAN.md](AGENTWARE_PLAN.md); do not upload this folder's code as the
> entry. Planning documents (README, AGENT.md, SAFETY.md drafts, this kit) may be carried over.

## Form answers (draft)

| Field | Answer |
|---|---|
| Project | Kestrel |
| Track | Open Track |
| One-line pitch | An always-on agent that finds how your robot will fail, trains a fix, and proves the fix works. No human in the loop. |
| Partner challenges | None, or Physical AI (Cyberwave) if an adapter is built |
| Repo | public, MIT |
| Video | ≤ 3:00, unlisted YouTube, per [DEMO.md](DEMO.md) |
| Keys needed | None. Optional: Anthropic API key (any standard tier) for the Claude report parser |

## Brief requirement → where it is satisfied

| Brief says | Kestrel |
|---|---|
| Runs unattended from trigger to result | Sentinel: scheduled cycles and inbox incidents start runs with no human; the trace shows 0 approvals |
| Takes real actions through real tools | 10 typed tools: simulates physics, trains models in subprocesses, writes checkpoints, promotes or rejects policies, writes reports |
| Clone → README → `.env.example` → working in < 15 min | `scripts/setup.*` installs everything (~5 min); no keys; the server starts the Sentinel itself |
| Name the API keys and tier | `.env.example`: none required; optional Anthropic key (standard tier) |
| Every run leaves a trace: saw / decided / tools / results | `traces/<run>/trace.jsonl` + Trace tab + `python kestrel.py trace <run>` |
| `README.md`, `AGENT.md`, `SAFETY.md`, `.env.example`, `src`, `traces/`, `tests/`, `LICENSE`, `.agentware.toml` | All present |
| Trap Pack results committed in `tests/` | Run `python scripts/run_trap_pack.py trap_pack/official --execute` at kickoff; commit `RESULTS.md`; Kestrel's own pack is already in `trap_pack/kestrel_traps/RESULTS.md` |
| No secrets in the repo | `.env` is git-ignored; no keys are used by default |
| Do no harm | Simulation only; no messages, no money, no network by default |

## Rubric → evidence to point judges at

| Criterion | Show them |
|---|---|
| Autonomy 30% | Sentinel tab; a trace with `Human approvals: 0`; a run started by `trigger: incident` or `trigger: schedule` |
| Usefulness 25% | [PITCH.md](PITCH.md): the robot half-marathon, the downtime and safety numbers, "CI for robot controllers" |
| Reliability 20% | Trap results (10/10 invariants); chaos-mode run (faults injected, retried, healed); interrupted-run resume; rejected candidates |
| Engineering 15% | Tool table and permissions (AGENT.md); 60+ tests; ARCHITECTURE.md; setup in under 15 min |
| Demo 10% | The video: unattended incident run → fix → proof → kill switch |
| Safety bonus +4 | Guardrails in code (SAFETY.md §2–8), live monitoring with cost, kill switch shown in the video, audit trail with `replay` |

## Kickoff-day checklist

- [ ] Every teammate registered on the form
- [ ] Fresh public repo created **after** 18:00 UTC Nov 27; MIT licence first commit
- [ ] Download the Trap Pack into `trap_pack/official/`; run the harness; commit `RESULTS.md` with real results
- [ ] Rebuild per plan; one full unattended demo run recorded; sample traces committed
- [ ] Timed fresh-clone setup test (< 15 min) on a clean venv
- [ ] Video uploaded unlisted; form submitted before 18:00 UTC Nov 30
- [ ] Optional: Near Miss write-up by Dec 7 (material in [NEAR_MISS.md](NEAR_MISS.md))
