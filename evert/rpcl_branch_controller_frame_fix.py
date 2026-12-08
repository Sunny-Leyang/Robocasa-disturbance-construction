"""Scoped repair of base-relative OSC goals in the D4 branch initializer.

The simulator state and source actions remain untouched. Importing this module
has no side effects; only the explicit context manager changes a branch module.
"""
from contextlib import contextmanager
import importlib
import numpy as np

VERSION = "rpcl-d4-branch-controller-frame-fix/1"


def rebase_current_pose_goals(env):
    before = env.sim.get_state().flatten().copy()
    records = []
    for robot in env.robots:
        composite = robot.composite_controller
        for name in composite.arms:
            controller = composite.part_controllers[name]
            if getattr(controller, "input_ref_frame", None) != "base":
                continue
            if (type(controller).__name__ != "OperationalSpaceController"
                    or controller.input_type != "delta"
                    or controller.interpolator_pos is not None
                    or controller.interpolator_ori is not None):
                raise ValueError("UNVERIFIED_BASE_RELATIVE_CONTROLLER_INITIALIZATION")
            if not (np.array_equal(controller.goal_pos, controller.ref_pos)
                    and np.array_equal(controller.goal_ori, controller.ref_ori_mat)):
                raise ValueError("CURRENT_POSE_RESET_REQUIRED_BEFORE_GOAL_REBASE")
            old_position = controller.goal_pos.copy()
            position = controller.world_to_origin_frame(controller.ref_pos)
            orientation = controller.goal_origin_to_eef_pose()[:3, :3]
            if not (np.allclose(controller.origin_pos + controller.origin_ori @ position,
                                controller.ref_pos, rtol=0, atol=1e-10)
                    and np.allclose(controller.origin_ori @ orientation,
                                    controller.ref_ori_mat, rtol=0, atol=1e-10)):
                raise ValueError("INITIALIZED_WORLD_EEF_GOAL_MISMATCH")
            controller.goal_pos = position.copy()
            controller.goal_ori = orientation.copy()
            records.append(dict(arm=name, goal_reference_frame="base",
                                old_world_goal_error_m=float(np.linalg.norm(
                                    controller.origin_pos + controller.origin_ori @ old_position
                                    - controller.ref_pos))))
    if not np.array_equal(env.sim.get_state().flatten(), before):
        raise ValueError("GOAL_REBASE_CHANGED_SOURCE_PHYSICAL_STATE")
    return records


@contextmanager
def corrected_branch_initializer(branch_module=None):
    branch = branch_module or importlib.import_module("branch_runtime_support_v1")
    original = branch.reinitialize_controllers

    def corrected(env):
        before = env.sim.get_state().flatten().copy()
        gripper_record = original(env)
        arms = rebase_current_pose_goals(env)
        if not np.array_equal(env.sim.get_state().flatten(), before):
            raise ValueError("D4_CONTROLLER_REPAIR_CHANGED_PHYSICS")
        return dict(gripper_record, arm_goal_frame_repair=dict(
            version=VERSION, arms=arms, physical_state_unchanged=True))

    branch.reinitialize_controllers = corrected
    try:
        yield
    finally:
        branch.reinitialize_controllers = original
