# Kestrel Autonomics

**Autonomous reliability testing and improvement for robot controllers.**

Kestrel Autonomics is a system for finding weaknesses in robot controllers, testing possible improvements, and checking whether those improvements are safe to adopt.

It uses a simulated quadruped robot in MuJoCo. Kestrel searches for conditions that cause the robot to fail, trains a candidate controller using reinforcement learning, and evaluates the candidate against the original controller. If the candidate does not meet the verification requirements, Kestrel retains the original baseline.

The goal is to make robot-controller testing more systematic, repeatable, and easier to inspect.

## The problem

A robot that performs well under normal conditions can still fail when its environment changes. A push, uneven ground, an obstacle, or a weakened motor can expose weaknesses that were not apparent during ordinary testing.

Finding and correcting these failures requires repeated experiments. A proposed improvement must also be checked against existing behaviour so that fixing one problem does not introduce another.

Kestrel automates this testing and evaluation cycle in simulation.

## How it works

Kestrel runs a 12-degree-of-freedom quadruped simulation using MuJoCo.

Its workflow has six main stages:

1. **Baseline evaluation:** Loads the original controller, verifies its integrity, and measures its performance under normal conditions.
2. **Stress testing:** Applies disturbances such as pushes, uneven terrain, obstacles, payload changes, and motor weakness to identify failure conditions.
3. **Failure analysis:** Examines the results and selects relevant failure scenarios for training.
4. **Candidate training:** Uses Proximal Policy Optimization (PPO) to train a candidate controller in an isolated process.
5. **Independent verification:** Compares the baseline and candidate on the same seeded scenarios. The decision is based on measured outcomes, not training reward.
6. **Report and decision:** Records the results. A candidate is promoted only if it satisfies the verification requirements. Otherwise, the baseline remains active.

Kestrel can also adapt its training plan after a rejected candidate, subject to its configured retry and resource limits.

## Autonomous operation

The Sentinel component supports unattended operation through:

- Scheduled hardening cycles.
- Incident reports placed in `inbox/incidents/`.

Runs can also be started manually through the command-line interface or application.

The incident intake component treats incoming reports as untrusted input. It extracts candidate physical conditions, validates them against simulator limits, and rejects embedded instructions that attempt to control the system.

## Safety and verification

Kestrel is designed to avoid accepting a controller simply because its training reward improved.

Its safeguards include:

- An original baseline policy that is checked for integrity.
- Candidate policies that must pass verification before promotion.
- Comparisons using identical seeded scenarios.
- Resource and run limits.
- A kill switch for stopping active work.
- Restricted handling of incident input.
- Run records, reports, and traces for inspection.

A rejected candidate does not replace the baseline.

Kestrel includes an emergency-stop control in the application and command-line/API controls. Consult `SAFETY.md` for the implemented safeguards and their locations in the code.

## Technology

| Component | Technology |
|---|---|
| Robot simulation | MuJoCo |
| Robot environment | Gymnasium |
| Policy training | Stable-Baselines3 PPO |
| Backend | Python, FastAPI |
| Frontend | React, TypeScript, Vite, Three.js |
| Persistence | SQLite |
| Monitoring | Server-Sent Events and WebSockets |
| Evaluation | Paired scenario testing and outcome-based verification |

## Installation

Python 3.11 is the version documented for the development environment. The setup scripts create a virtual environment and install the required packages.

**Windows PowerShell**

```powershell
.\scripts\setup.ps1
```

**macOS / Linux**

```bash
./scripts/setup.sh
```

The setup process may download Python packages, including CPU-enabled PyTorch. Installation time depends on your computer and internet connection.

## Start the application

After installation:

```powershell
.\.venv\Scripts\python -m backend.app
```

Open:

```text
http://127.0.0.1:8000
```

The backend starts the Sentinel unless it has been disabled in the environment configuration.

To disable automatic Sentinel startup, set:

```env
KESTREL_SENTINEL=0
```

in your `.env` file.

## Run Kestrel from the command line

Start the Sentinel:

```powershell
.\.venv\Scripts\python kestrel.py sentinel
```

Run stress testing:

```powershell
.\.venv\Scripts\python kestrel.py break --experiments 30
```

Run an autonomous evaluation using the quick profile:

```powershell
.\.venv\Scripts\python kestrel.py autopilot --profile quick
```

Check system status:

```powershell
.\.venv\Scripts\python kestrel.py status
```

Stop active work:

```powershell
.\.venv\Scripts\python kestrel.py kill --reason "Manual stop"
```

Reset the kill switch:

```powershell
.\.venv\Scripts\python kestrel.py reset-kill
```

For available options and additional commands, use:

```powershell
.\.venv\Scripts\python kestrel.py --help
```

## Application interface

The application provides the following workspaces:

| Workspace | Purpose |
|---|---|
| Sentinel | Displays autonomous operation, incident intake, and scheduling information |
| Autopilot | Shows the evaluation pipeline, experiments, training, and verification |
| Break It | Runs stress tests to identify failure conditions |
| Recovery | Compares baseline and candidate behaviour on recorded scenarios |
| Trace | Displays recorded tool calls and decisions |
| Report | Presents run results and remaining weaknesses |
| Playground | Allows interactive testing of the simulated robot |

The interface also provides an emergency-stop control. See `SAFETY.md` for details about the safety mechanisms.

## Evidence and results

Kestrel records run information so that its decisions can be inspected.

| Directory | Purpose |
|---|---|
| `experiments/` | SQLite database containing run and experiment records |
| `policies/` | Baseline and candidate controller files |
| `traces/` | Run traces and experiment-level simulation records |
| `reports/` | Generated run reports |
| `inbox/incidents/` | Incident reports waiting for processing |
| `inbox/processed/` | Processed incident files |

Use the report and trace associated with a specific run when evaluating its results. Do not assume that every historical trace represents a run performed during the Agentware hackathon.

## Agentware Trap Pack

The repository includes the official Agentware 2026 Trap Pack under:

```text
trap_pack/official/agentware-trap-pack/
```

Kestrel's custom adversarial test fixtures are stored separately under:

```text
trap_pack/kestrel_traps/
```

These are different test suites and their results should not be combined.

The official evaluation record is maintained in:

```text
tests/trap-pack/RESULTS.md
```

Consult that file for the per-case outcomes and evidence status. A result should only be considered verified when its execution record and supporting evidence are available.

## Run the tests

Run the test suite with:

```powershell
.\.venv\Scripts\python -m pytest tests -q
```

The test suite covers areas including simulation, failure detection, stress search, verification, training, orchestration, persistence, and safety.

Test totals and pass rates can change as the project changes. Run the command above to obtain the current result rather than relying on a previously recorded count.

## Configuration and API keys

The default workflow is designed to use local simulation and offline incident parsing.

An optional Anthropic integration is documented for language-model-assisted report extraction. It requires an API key and may incur usage charges. It is not required for the default offline workflow.

See `.env.example` for the available configuration options.

## Limitations

- Kestrel currently evaluates a simulated quadruped in MuJoCo.
- It has not been validated on a physical robot.
- Simulation results do not establish real-world safety or sim-to-real performance.
- The system does not solve every failure condition. Some disturbances may remain unresolved.
- A candidate controller is not guaranteed to pass verification.
- Runtime depends on the selected profile, hardware, and whether additional training attempts are required.

Kestrel is a research and engineering prototype for autonomous robot-controller testing. It is not a robotics safety certification system.

## Project structure

```text
backend/       FastAPI application
common/        Shared configuration, persistence, and safety utilities
frontend/      React and TypeScript application
intake/        Incident input processing
orchestrator/  Run management, search, verification, and reporting
policies/      Baseline and candidate policies
simulation/    MuJoCo robot and simulation environment
training/      PPO training implementation
trap_pack/     Official and custom adversarial test fixtures
tests/         Automated tests
traces/        Run and experiment evidence
reports/       Generated reports
scripts/       Setup and utility scripts
docs/          Architecture, submission, pitch, and demo documentation
```

## License

This project is released under the MIT License. See `LICENSE` for details.
