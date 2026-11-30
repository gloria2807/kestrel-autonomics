# Agentware 2026 Submission Notes

## Project

| Field | Details |
|---|---|
| Project name | Kestrel Autonomics |
| Track | Open Track |
| Repository | https://github.com/gloria2807/kestrel-autonomics |
| License | MIT |
| Partner challenges | None claimed |
| Demo video | Add the final public or unlisted video URL before submission |
| Default API requirements | Local workflow; no API key required for offline operation |
| Optional integration | Anthropic API integration for language-model-assisted incident extraction |

## Project description

Kestrel Autonomics is an autonomous reliability-testing system for robot controllers. It uses a simulated quadruped in MuJoCo to identify failure conditions, train candidate controller improvements, and evaluate those candidates against an unchanged baseline.

A candidate is promoted only if it satisfies the configured verification requirements. Otherwise, Kestrel retains the baseline. Runs produce reports and trace records that can be inspected.

The system currently operates in simulation and has not been validated on a physical robot.

## Project evidence

The repository contains:

- A MuJoCo quadruped simulation.
- A stress-testing and failure-search workflow.
- PPO-based candidate training.
- An outcome-based verification gate.
- Baseline and candidate policy management.
- Incident intake and autonomous scheduling components.
- Monitoring, reporting, and trace functionality.
- An official Agentware Trap Pack evaluation record.
- A separate custom Kestrel trap suite.

- [ ] Resolve any code-provenance or eligibility questions with the organisers.
- [ ] Ensure all claims in the submission are supported by evidence.
