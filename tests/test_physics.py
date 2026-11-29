import mujoco
import numpy as np
import pytest

from simulation.env import OBS_DIM, KestrelEnv
from simulation.policy import BaselinePolicy, run_episode, scene_description
from simulation.robot import NU, build_model
from simulation.scenario import Push, Scenario, ScenarioValidationError


def test_environment_initialises_with_articulated_robot():
    env = KestrelEnv(scenario=Scenario())
    obs, info = env.reset()
    assert obs.shape == (OBS_DIM,) and np.all(np.isfinite(obs))
    m = env.model
    assert m.nu == NU == 12                       # 12 actuated joints
    assert m.njnt == 13                           # free joint + 12 hinges
    assert m.opt.gravity[2] < -9.0                # gravity is on
    assert env.data.qpos[2] > 0.25                # starts standing


def test_zero_action_is_exactly_the_baseline_and_physics_is_deterministic():
    sc = Scenario(pushes=[Push(120, 90, 2.0, 0.15)], seed=3)
    a = run_episode(BaselinePolicy(), sc).metrics
    b = run_episode(BaselinePolicy(), sc).metrics
    assert a == b


def test_baseline_completes_nominal_task():
    m = run_episode(BaselinePolicy(), Scenario()).metrics
    assert m["passed"] and not m["fell"] and m["distance_m"] >= 2.0


@pytest.mark.parametrize("sc,reason", [
    (Scenario(pushes=[Push(330, 90, 2.0, 0.15)]), "fall"),
    (Scenario(obstacle_height_m=0.12), "task_incomplete"),
    (Scenario(motor_strength=0.35), "task_incomplete"),
])
def test_failure_detection_from_physics(sc, reason):
    m = run_episode(BaselinePolicy(), sc).metrics
    assert not m["passed"]
    assert m["failure_reason"] == reason
    if reason == "fall":
        assert m["fell"] and m["fall_time_s"] > 2.0 and m["fall_cause"]
        assert m["recoveries"][0]["recovered"] is False


def test_push_recovery_measured():
    m = run_episode(BaselinePolicy(), Scenario(pushes=[Push(100, 90, 2.0, 0.15)])).metrics
    assert m["recoveries"][0]["recovered"] is True
    assert 0 <= m["recoveries"][0]["recovery_time_s"] <= 2.5


def test_disturbances_change_the_physical_model():
    m1 = build_model(Scenario())
    m2 = build_model(Scenario(friction=0.1, payload_kg=5.0, motor_strength=0.5, terrain_roughness_m=0.05,
                              obstacle_height_m=0.1))
    floor = mujoco.mj_name2id(m2, mujoco.mjtObj.mjOBJ_GEOM, "floor")
    assert m2.geom_friction[floor][0] == pytest.approx(0.1)
    assert m2.body_subtreemass[1] == pytest.approx(m1.body_subtreemass[1] + 5.0, rel=1e-3)
    assert m2.actuator_gainprm[0][0] == pytest.approx(m1.actuator_gainprm[0][0] * 0.5)
    assert np.max(m2.hfield_data) > 0 and np.max(m1.hfield_data) == 0
    assert mujoco.mj_name2id(m2, mujoco.mjtObj.mjOBJ_GEOM, "obstacle") >= 0


@pytest.mark.parametrize("bad", [
    dict(friction=0.0), dict(friction=float("nan")), dict(payload_kg=50), dict(motor_strength=0.1),
    dict(pushes=[Push(1000, 0)]), dict(pushes=[Push(400, 0, 2.0, 0.4)]),  # impulse too large
    dict(pushes=[Push(100, 0, 7.9, 0.2)]), dict(pushes=[Push(50, 0)] * 4), dict(duration_s=100),
])
def test_invalid_disturbances_rejected(bad):
    with pytest.raises(ScenarioValidationError):
        Scenario(**bad).validate()


def test_live_push_validated():
    env = KestrelEnv(scenario=Scenario())
    env.reset()
    with pytest.raises(ScenarioValidationError):
        env.apply_live_push(5000, 0)
    env.apply_live_push(200, 90)
    assert env._push_force()[1] == pytest.approx(200)


def test_trace_and_scene_description():
    res = run_episode(BaselinePolicy(), Scenario(), record=True)
    scene = scene_description(Scenario())
    nb = len(scene["bodies"])
    assert nb == 13
    assert len(res.frames) > 150
    assert len(res.frames[0]) == 1 + nb * 7
    assert len(res.telemetry) == len(res.frames)


def test_failure_records_robot_state():
    fall = run_episode(BaselinePolicy(), Scenario(pushes=[Push(330, 90, 2.0, 0.15)])).metrics
    st = fall["state_at_failure"]
    assert st["t"] == pytest.approx(fall["fall_time_s"], abs=0.03)
    assert len(st["joint_pos"]) == 12 and len(st["torso_quat_wxyz"]) == 4 and st["tilt_deg"] > 59
    blocked = run_episode(BaselinePolicy(), Scenario(obstacle_height_m=0.12)).metrics
    assert blocked["state_at_failure"]["note"].startswith("end-of-episode")
    assert run_episode(BaselinePolicy(), Scenario()).metrics["state_at_failure"] is None
