# Kestrel Autonomics: Project Pitch

## The problem

Robot controllers can perform well in controlled demonstrations and still fail when conditions change. A push, uneven ground, an obstacle, or a change in payload can expose weaknesses that ordinary testing misses.

Finding these weaknesses takes repeated experiments. Improving a controller introduces another challenge: a change that fixes one failure can also damage behaviour that previously worked.

Robotics teams need a systematic way to test controllers, investigate failures, and verify proposed improvements before adopting them.

## The solution

Kestrel Autonomics automates this process in simulation.

It operates a quadruped robot in MuJoCo, searches for conditions that cause failures, trains candidate controller improvements using reinforcement learning, and checks those candidates against the original baseline.

Kestrel does not accept a candidate simply because its training reward improves. It uses a separate verification process to compare the baseline and candidate on the same seeded scenarios.

If the candidate fails the configured checks, the original baseline is retained.

## How it works

1. **Evaluate:** Kestrel measures the baseline controller under normal conditions.
2. **Stress test:** It applies disturbances to identify the robot's failure conditions.
3. **Analyse:** It selects relevant failure scenarios for training.
4. **Train:** It uses PPO to train a candidate controller in an isolated process.
5. **Verify:** It compares the candidate with the baseline using measured simulation outcomes.
6. **Report:** It records the result, including whether the candidate was accepted or rejected.

The Sentinel component also supports scheduled runs and incident-driven operation.

## Why an autonomous agent?

The next experiment depends on the results of the previous one. Kestrel must identify where the robot failed, choose what to test next, decide which failures are relevant to training, and interpret the verification results.

Automating these connected decisions makes the testing process more systematic and allows it to run without a person directing every experiment.

## Engineering approach

Kestrel combines:

- MuJoCo for robot simulation.
- Gymnasium for the simulation environment.
- Stable-Baselines3 PPO for candidate training.
- FastAPI for the backend.
- React, TypeScript, and Three.js for the application interface.
- SQLite for persistent run records.
- Traces and reports for inspection.

Its baseline-and-candidate design is central to the system. The original controller remains the reference point, and a candidate must pass the verification gate before it can replace that baseline.

## Current scope and limitations

Kestrel currently operates on a simulated quadruped in MuJoCo. It has not been validated on a physical robot, and its simulation results do not establish real-world safety.

The system can identify and improve some failure conditions, but it does not guarantee that every failure can be corrected. Its reports should be used to understand what was tested, what passed, what failed, and what remains unresolved.

Kestrel is a prototype for autonomous robot-controller reliability testing, not a safety certification system.
