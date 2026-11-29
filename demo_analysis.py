"""Examine simulation behavior for demo narrative."""
import sys
sys.path.insert(0, 'src')

from kestrel.sim.scenario import Scenario, Push
from kestrel.sim.episode import run_episode, ZeroPolicy

# Create a narrative-worthy scenario: robot gets pushed from the side
# and has to recover
s = Scenario(
    seed=42,
    pushes=[Push(180, 90, 2.0, 0.15)],  # push from left at t=2s
    duration_s=8.0
)

# Run with zero policy (baseline) - should fail
r = run_episode(s, ZeroPolicy(), record=False)
print(f'Baseline with push: passed={r.metrics["passed"]}')
print(f'  failure_reason: {r.metrics["failure_reason"]}')
print(f'  fell: {r.metrics["fell"]}')
print(f'  distance_m: {r.metrics["distance_m"]}')
print(f'  max_tilt_deg: {r.metrics["max_tilt_deg"]}')

# Now run with zero policy but NO push - baseline nominal
s2 = Scenario(seed=0, duration_s=8.0)
r2 = run_episode(s2, ZeroPolicy(), record=False)
print(f'\nBaseline nominal: passed={r2.metrics["passed"]}')
print(f'  distance_m: {r2.metrics["distance_m"]}')
print(f'  max_tilt_deg: {r2.metrics["max_tilt_deg"]}')

# Show what the robot experiences
from kestrel.sim.metrics import tilt_deg, EpisodeMonitor
from kestrel.sim.robot import build_xml, build_model
import mujoco
import numpy as np

print('\n--- Simulation details ---')
print(f'Scenario: {s.describe()}')
print(f'Push: 180N at 90deg (from left) starting at 2s, lasting 0.15s')
print('The robot is walking forward when it receives a lateral push.')
print('The baseline CPG controller has no feedback to correct for the push.')
print('Result: the robot falls to the side within the 8-second episode.')