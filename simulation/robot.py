"""MJCF model of the Kestrel K1 quadruped and the world it is tested in.

12 actuated DOF (abduction, hip pitch, knee per leg), position servos with torque limits,
a free-floating torso, a heightfield floor, and an optional step obstacle.
The XML is generated per scenario so that friction, payload, motor strength and obstacles
are real physical model parameters, not visual overlays.
"""
from __future__ import annotations

import functools

import mujoco
import numpy as np

from .scenario import Scenario

LEGS = ("FL", "FR", "RL", "RR")
LEG_SIGN = {"FL": (1, 1), "FR": (1, -1), "RL": (-1, 1), "RR": (-1, -1)}
JOINTS_PER_LEG = ("abd", "hip", "knee")
JOINT_NAMES = [f"{leg}_{j}" for leg in LEGS for j in JOINTS_PER_LEG]
NU = len(JOINT_NAMES)

TORSO_HALF = (0.24, 0.10, 0.05)
HIP_X, HIP_Y = 0.20, 0.10
THIGH_L, CALF_L = 0.20, 0.20
FOOT_R = 0.022

JOINT_RANGE = {"abd": (-0.6, 0.6), "hip": (-1.0, 2.0), "knee": (-2.6, -0.4)}
KP, KV = 70.0, 1.5
TORQUE_LIMIT = 33.0

TIMESTEP = 0.004
FRAME_SKIP = 5  # 50 Hz control

# Heightfield covers x in [-2, 8], y in [-3, 3]
HF_CENTER = (3.0, 0.0)
HF_RX, HF_RY = 5.0, 3.0
HF_NCOL, HF_NROW = 201, 121
HF_ZMAX = 0.2


def _leg_xml(leg: str, kp: float) -> str:
    sx, sy = LEG_SIGN[leg]
    return f"""
      <body name="{leg}_hipbody" pos="{sx*HIP_X} {sy*HIP_Y} 0">
        <joint name="{leg}_abd" axis="1 0 0" range="{JOINT_RANGE['abd'][0]} {JOINT_RANGE['abd'][1]}"/>
        <geom name="{leg}_motor" type="cylinder" size="0.04 0.03" euler="1.5708 0 0" pos="0 {sy*0.03} 0" mass="0.5" rgba="0.059 0.141 0.098 1"/>
        <body name="{leg}_thigh" pos="0 {sy*0.07} 0">
          <joint name="{leg}_hip" axis="0 1 0" range="{JOINT_RANGE['hip'][0]} {JOINT_RANGE['hip'][1]}"/>
          <geom name="{leg}_thigh" type="capsule" fromto="0 0 0 0 0 {-THIGH_L}" size="0.026" mass="1.0" rgba="0.863 0.941 0.894 1"/>
          <body name="{leg}_calf" pos="0 0 {-THIGH_L}">
            <joint name="{leg}_knee" axis="0 1 0" range="{JOINT_RANGE['knee'][0]} {JOINT_RANGE['knee'][1]}"/>
            <geom name="{leg}_calf" type="capsule" fromto="0 0 0 0 0 {-CALF_L}" size="0.017" mass="0.3" rgba="0.122 0.239 0.184 1"/>
            <geom name="{leg}_foot" type="sphere" pos="0 0 {-CALF_L}" size="{FOOT_R}" mass="0.06" rgba="0.169 0.851 0.541 1"/>
          </body>
        </body>
      </body>"""


def build_xml(sc: Scenario) -> str:
    kp = KP * sc.motor_strength
    torque = TORQUE_LIMIT * sc.motor_strength
    legs = "".join(_leg_xml(leg, kp) for leg in LEGS)
    actuators = "\n".join(
        f'    <position name="{j}_act" joint="{j}" kp="{kp:.3f}" kv="{KV*sc.motor_strength:.3f}" '
        f'forcerange="{-torque:.2f} {torque:.2f}"/>'
        for j in JOINT_NAMES
    )
    obstacle = ""
    if sc.obstacle_height_m > 0.0:
        h = sc.obstacle_height_m / 2
        obstacle = (
            f'<geom name="obstacle" type="box" size="0.25 1.5 {h:.4f}" '
            f'pos="{sc.obstacle_x_m + 0.25:.3f} 0 {h:.4f}" rgba="0.718 0.796 0.749 1" contype="1" conaffinity="2" '
            f'friction="{sc.friction} 0.02 0.01"/>'
        )
    payload = ""
    if sc.payload_kg > 0.0:
        payload = (
            f'<geom name="payload" type="box" size="0.08 0.07 0.04" pos="{sc.payload_offset_m:.3f} 0 0.09" '
            f'mass="{sc.payload_kg:.3f}" rgba="0.631 0.361 0.027 1"/>'
        )
    return f"""
<mujoco model="kestrel_k1">
  <compiler angle="radian" autolimits="true"/>
  <option timestep="{TIMESTEP}" integrator="implicitfast"/>
  <default>
    <joint damping="0.4" armature="0.02"/>
    <geom contype="2" conaffinity="1" condim="3" friction="{sc.friction} 0.02 0.01"/>
  </default>
  <asset>
    <hfield name="terrain" nrow="{HF_NROW}" ncol="{HF_NCOL}" size="{HF_RX} {HF_RY} {HF_ZMAX} 0.1"/>
  </asset>
  <worldbody>
    <light pos="0 0 4" dir="0 0 -1"/>
    <geom name="floor" type="hfield" hfield="terrain" pos="{HF_CENTER[0]} {HF_CENTER[1]} 0" contype="1" conaffinity="2"
          friction="{sc.friction} 0.02 0.01" rgba="0.2 0.21 0.23 1"/>
    {obstacle}
    <body name="torso" pos="0 0 0.36">
      <freejoint name="root"/>
      <geom name="torso" type="box" size="{TORSO_HALF[0]} {TORSO_HALF[1]} {TORSO_HALF[2]}" mass="8.0" rgba="0.086 0.192 0.149 1"/>
      <geom name="head" type="box" size="0.04 0.07 0.035" pos="{TORSO_HALF[0]+0.02} 0 0.01" mass="0.3" rgba="0.055 0.541 0.333 1"/>
      {payload}
      <site name="imu" pos="0 0 0"/>
      {legs}
    </body>
  </worldbody>
  <actuator>
{actuators}
  </actuator>
</mujoco>"""


def terrain_heights(roughness: float, seed: int) -> np.ndarray:
    """Smooth random bumps (sum of Gaussian blobs) normalised to [0, roughness] metres.

    The start zone (x < 0.4 m) is kept flat so the robot always starts on solid ground.
    Returns array of shape (nrow, ncol) in metres.
    """
    if roughness <= 0:
        return np.zeros((HF_NROW, HF_NCOL))
    rng = np.random.default_rng(seed)
    xs = np.linspace(HF_CENTER[0] - HF_RX, HF_CENTER[0] + HF_RX, HF_NCOL)
    ys = np.linspace(HF_CENTER[1] - HF_RY, HF_CENTER[1] + HF_RY, HF_NROW)
    X, Y = np.meshgrid(xs, ys)
    h = np.zeros_like(X)
    for _ in range(140):
        cx, cy = rng.uniform(-1, 8), rng.uniform(-3, 3)
        s = rng.uniform(0.08, 0.3)
        h += rng.uniform(0.3, 1.0) * np.exp(-((X - cx) ** 2 + (Y - cy) ** 2) / (2 * s * s))
    h = h / max(h.max(), 1e-9) * roughness
    ramp = np.clip((X - 0.4) / 0.4, 0.0, 1.0)
    return h * ramp


@functools.lru_cache(maxsize=64)
def _compiled(xml: str) -> mujoco.MjModel:
    return mujoco.MjModel.from_xml_string(xml)


@functools.lru_cache(maxsize=32)
def _terrain_cached(roughness: float, seed: int) -> np.ndarray:
    return terrain_heights(roughness, seed)


def build_model(sc: Scenario) -> mujoco.MjModel:
    """Compile (cached) and return a fresh copy of the model for this scenario."""
    base = _compiled(build_xml(sc))
    model = base.__copy__() if hasattr(base, "__copy__") else mujoco.MjModel.from_xml_string(build_xml(sc))
    h = _terrain_cached(round(sc.terrain_roughness_m, 5), sc.terrain_seed)
    model.hfield_data[:] = (h / HF_ZMAX).astype(np.float32).ravel()
    return model


def nominal_pose() -> np.ndarray:
    """Standing joint targets in JOINT_NAMES order."""
    from .gait import STAND_HIP, STAND_KNEE

    q = []
    for _leg in LEGS:
        q += [0.0, STAND_HIP, STAND_KNEE]
    return np.array(q)


def joint_limits() -> tuple[np.ndarray, np.ndarray]:
    lo = np.array([JOINT_RANGE[j.split("_")[1]][0] for j in JOINT_NAMES])
    hi = np.array([JOINT_RANGE[j.split("_")[1]][1] for j in JOINT_NAMES])
    return lo, hi
