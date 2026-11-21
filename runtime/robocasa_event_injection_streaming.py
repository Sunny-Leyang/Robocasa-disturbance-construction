#!/usr/bin/env python3
"""Shared RoboCasa replay and Stage-B event injection utilities.

The generated files are RPCL-compatible HDF5 sequences. A source LeRobot
episode is anchored to its recorded MuJoCo states before the event, then
continued open-loop after the injected disturbance or execution failure.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import re
import sys
import time
from d3_streaming_io import StreamingRGB, staged_hdf5, encode_video_from_hdf5
from pathlib import Path
from typing import Any, Iterable


# Keep RoboCasa and its matching local robosuite source together when this
# script is called by absolute path from a clean shell.
_WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
for _local_source in (_WORKSPACE_ROOT / "robosuite", _WORKSPACE_ROOT / "robocasa"):
    if _local_source.is_dir() and str(_local_source) not in sys.path:
        sys.path.insert(0, str(_local_source))

import h5py
import imageio.v2 as imageio
import numpy as np
import pandas as pd
import robocasa
import robosuite

from robocasa.scripts.dataset_scripts.playback_dataset import reset_to
from robocasa.utils import lerobot_utils as LU

from robocasa_lerobot_to_rpcl import (
    build_embodied_state_26d,
    load_required_dependencies,
)


load_required_dependencies()


SCHEMA_VERSION = "rpcl_stage_b_event_v2"
ENV_ACTION_GRIPPER_INDEX = 6
LEROBOT_ACTION_GRIPPER_INDEX = 11
ENV_ACTION_SCHEMA = {
    "eef_position": [0, 3],
    "eef_rotation": [3, 6],
    "gripper_close": [6, 7],
    "base_motion": [7, 11],
    "control_mode": [11, 12],
}
LEROBOT_ACTION_SCHEMA = {
    "base_motion": [0, 4],
    "control_mode": [4, 5],
    "eef_position": [5, 8],
    "eef_rotation": [8, 11],
    "gripper_close": [11, 12],
}
DISTURBANCE_TYPES = (
    "manipulation_target_changed",
    "reference_or_receptacle_changed",
    "path_or_workspace_obstruction",
    "task_precondition_violated",
)
FAILURE_TYPES = (
    "no_gripper_close",
    "premature_gripper_release",
    "eef_translation_offset",
    "eef_rotation_offset",
    "truncate_skill",
)


def _json_default(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def _read_optional_column(
    dataframe: pd.DataFrame,
    name: str,
    length: int,
    dtype: Any,
    default: Any,
) -> np.ndarray:
    if name not in dataframe.columns:
        return np.full(length, default, dtype=dtype)
    return dataframe[name].to_numpy(dtype=dtype)


def _episode_index_from_path(path: Path) -> int | None:
    match = re.fullmatch(r"episode_(\d+)", path.stem)
    return None if match is None else int(match.group(1))


def collect_episode_indices(root: Path) -> list[int]:
    """Return episode indices available in the LeRobot parquet tree."""
    paths = sorted((root / "data").rglob("episode_*.parquet"))
    indices = [_episode_index_from_path(path) for path in paths]
    return sorted({index for index in indices if index is not None})


def select_episode_indices(
    root: Path,
    requested: list[int] | None,
    max_episodes: int | None,
) -> list[int]:
    available = collect_episode_indices(root)
    if requested:
        missing = sorted(set(requested) - set(available))
        if missing:
            raise FileNotFoundError(f"Requested episode indices are missing: {missing}")
        return requested
    if max_episodes is not None:
        return available[: max(0, max_episodes)]
    return available


def _load_dataset_meta(root: Path) -> dict[str, Any]:
    path = root / "extras" / "dataset_meta.json"
    if not path.exists():
        raise FileNotFoundError(
            f"Missing {path}. The RoboCasa LeRobot dataset must contain extras/dataset_meta.json."
        )
    return json.loads(path.read_text(encoding="utf-8"))


def _load_episode(root: Path, episode_index: int) -> dict[str, Any]:
    parquet_paths = sorted((root / "data").rglob(f"episode_{episode_index:06d}.parquet"))
    if not parquet_paths:
        raise FileNotFoundError(f"No parquet found for episode {episode_index} under {root}")
    dataframe = pd.read_parquet(parquet_paths[0])
    states = LU.get_episode_states(root, episode_index)
    if "action" not in dataframe.columns:
        raise KeyError(f"Episode {episode_index} parquet is missing the action column.")
    lerobot_actions = np.stack(dataframe["action"].to_list()).astype(np.float64)
    env_actions = LU.get_episode_actions(root, episode_index)
    model_xml = LU.get_episode_model_xml(root, episode_index)
    episode_meta = LU.get_episode_meta(root, episode_index)

    lengths = {
        "parquet": len(dataframe), "states": len(states),
        "native_actions": len(env_actions), "lerobot_actions": len(lerobot_actions),
    }
    if len(set(lengths.values())) != 1:
        # A truncated intersection is not the complete official episode. Keep the
        # inputs intact and fail before constructing a simulator or output file.
        raise ValueError(f"SOURCE_ARRAY_LENGTH_MISMATCH:{lengths}")
    length = len(dataframe)
    if length < 2:
        raise ValueError(f"Episode {episode_index} is too short: {length} frames")
    if env_actions.shape != (length, 12):
        raise ValueError(f"Expected replay action shape [{length},12], got {env_actions.shape}")
    if lerobot_actions.shape != (length, 12):
        raise ValueError(
            f"Expected LeRobot action shape [{length},12], got {lerobot_actions.shape}"
        )

    return {
        "dataframe": dataframe,
        "states": np.asarray(states),
        "env_actions": np.asarray(env_actions, dtype=np.float64),
        "lerobot_actions": np.asarray(lerobot_actions, dtype=np.float64),
        "model_xml": model_xml,
        "episode_meta": episode_meta,
        "parquet_path": str(parquet_paths[0]),
    }


def _make_env(root: Path, args: argparse.Namespace):
    dataset_meta = _load_dataset_meta(root)
    env_args = dataset_meta["env_args"]
    env_kwargs = copy.deepcopy(env_args["env_kwargs"])
    env_kwargs["env_name"] = env_args["env_name"]
    env_kwargs["has_renderer"] = False
    env_kwargs["has_offscreen_renderer"] = True
    env_kwargs["use_camera_obs"] = False
    env_kwargs["ignore_done"] = True
    seed = getattr(args, "rpcl_simulation_seed", None)
    if seed is not None:
        env_kwargs["seed"] = seed
    if args.render_gpu_device_id is not None:
        env_kwargs["render_gpu_device_id"] = int(args.render_gpu_device_id)
    return robosuite.make(**env_kwargs), env_args


def _observation_state(observation: dict[str, Any]) -> np.ndarray:
    keys = (
        "robot0_base_pos",
        "robot0_base_quat",
        "robot0_base_to_eef_pos",
        "robot0_base_to_eef_quat",
        "robot0_gripper_qpos",
    )
    missing = [key for key in keys if key not in observation]
    if missing:
        raise KeyError(f"RoboCasa observation is missing state keys: {missing}")
    state = np.concatenate([np.asarray(observation[key]).reshape(-1) for key in keys])
    if state.shape != (16,):
        raise ValueError(f"Expected 16D RPCL state, got {state.shape}")
    return state.astype(np.float32)


def _normalize_quat_wxyz(quat: np.ndarray) -> np.ndarray:
    quat = np.asarray(quat, dtype=np.float64)
    norm = np.linalg.norm(quat)
    if norm < 1e-8:
        raise ValueError("Quaternion norm is too small.")
    return quat / norm


def _quat_mul_wxyz(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    aw, ax, ay, az = _normalize_quat_wxyz(first)
    bw, bx, by, bz = _normalize_quat_wxyz(second)
    return _normalize_quat_wxyz(
        np.array(
            [
                aw * bw - ax * bx - ay * by - az * bz,
                aw * bx + ax * bw + ay * bz - az * by,
                aw * by - ax * bz + ay * bw + az * bx,
                aw * bz + ax * by - ay * bx + az * bw,
            ],
            dtype=np.float64,
        )
    )


def _quat_from_rpy_xyz(roll: float, pitch: float, yaw: float) -> np.ndarray:
    """Return a wxyz quaternion for world-frame XYZ RPY rotation."""
    cr, sr = math.cos(roll / 2.0), math.sin(roll / 2.0)
    cp, sp = math.cos(pitch / 2.0), math.sin(pitch / 2.0)
    cy, sy = math.cos(yaw / 2.0), math.sin(yaw / 2.0)
    return _normalize_quat_wxyz(
        np.array(
            [
                cr * cp * cy + sr * sp * sy,
                sr * cp * cy - cr * sp * sy,
                cr * sp * cy + sr * cp * sy,
                cr * cp * sy - sr * sp * cy,
            ],
            dtype=np.float64,
        )
    )


def _get_joint_velocity_slice(sim: Any, joint_name: str) -> slice | int | tuple[int, int]:
    return sim.model.get_joint_qvel_addr(joint_name)


def _zero_joint_velocity(sim: Any, joint_name: str) -> None:
    address = _get_joint_velocity_slice(sim, joint_name)
    if isinstance(address, tuple):
        sim.data.qvel[address[0] : address[1]] = 0.0
    else:
        sim.data.qvel[address] = 0.0


def _object_pose(env: Any, object_name: str) -> tuple[str, np.ndarray, int]:
    objects = getattr(env, "objects", {})
    if object_name not in objects:
        available = sorted(str(name) for name in objects)
        raise KeyError(
            f"Object {object_name!r} is not present in this episode. "
            f"Available movable objects: {available}"
        )
    obj = objects[object_name]
    joints = getattr(obj, "joints", None) or []
    if not joints:
        raise ValueError(f"Object {object_name!r} has no MuJoCo joint.")
    joint_name = str(joints[0])
    qpos = np.array(
        env.sim.data.get_joint_qpos(joint_name),
        dtype=np.float64,
        copy=True,
    )
    if qpos.shape != (7,):
        raise ValueError(
            f"Object {object_name!r} is not a free-joint object: "
            f"joint={joint_name}, qpos_shape={qpos.shape}. "
            "Use --joint-name/--joint-value for an articulated joint."
        )
    body_id = int(env.obj_body_id[object_name])
    return joint_name, qpos, body_id


def _eef_position_for_diagnostics(env: Any) -> np.ndarray:
    ids = getattr(env.robots[0], "eef_site_id", {})
    if ids:
        arm = "right" if "right" in ids else next(iter(ids))
        return np.asarray(env.sim.data.site_xpos[ids[arm]], dtype=np.float64).copy()
    for index in range(int(env.sim.model.nsite)):
        name = str(env.sim.model.site_id2name(index) or "").lower()
        if "eef" in name and "target" not in name:
            return np.asarray(env.sim.data.site_xpos[index], dtype=np.float64).copy()
    raise RuntimeError("Could not locate an EEF site for D3 diagnostics")


def _body_name(model: Any, body_id: int) -> str:
    try:
        return str(model.body_id2name(int(body_id)) or "")
    except Exception:
        return f"body_{int(body_id)}"


def _body_descendants_for_contacts(model: Any, body_id: int) -> set[int]:
    descendants = {int(body_id)}
    parents = np.asarray(model.body_parentid, dtype=np.int64)
    changed = True
    while changed:
        changed = False
        for child, parent in enumerate(parents):
            if int(parent) in descendants and int(child) not in descendants:
                descendants.add(int(child))
                changed = True
    return descendants


def _d3_contact_flags(env: Any, object_body_id: int) -> dict[str, Any]:
    model = env.sim.model
    object_bodies = _body_descendants_for_contacts(model, object_body_id)
    gripper = False
    robot = False
    non_robot = False
    other_names: list[str] = []
    for index in range(int(env.sim.data.ncon)):
        contact = env.sim.data.contact[index]
        geom_ids = (int(contact.geom1), int(contact.geom2))
        body_ids = tuple(int(model.geom_bodyid[geom_id]) for geom_id in geom_ids)
        if not (body_ids[0] in object_bodies or body_ids[1] in object_bodies):
            continue
        other_body = body_ids[1] if body_ids[0] in object_bodies else body_ids[0]
        name = _body_name(model, other_body)
        lowered = name.lower()
        if any(token in lowered for token in ("gripper", "finger", "eef", "hand")):
            gripper = True
            robot = True
        elif "robot" in lowered:
            robot = True
        elif not any(token in lowered for token in ("table", "floor", "world", "arena")):
            non_robot = True
        if name and name not in other_names:
            other_names.append(name)
    return {
        "gripper_contact": bool(gripper),
        "robot_link_contact": bool(robot),
        "non_robot_contact": bool(non_robot),
        "other_body_names": other_names[:32],
    }


def list_episode_objects(root: Path, episode_index: int, args: argparse.Namespace) -> None:
    """Print object names and joint states at a recorded episode frame."""
    episode = _load_episode(root, episode_index)
    frame_index = 0 if args.intervention_frame is None else int(args.intervention_frame)
    if not 0 <= frame_index < len(episode["states"]):
        raise ValueError(
            f"list frame must be in [0, {len(episode['states']) - 1}], got {frame_index}"
        )
    env, _ = _make_env(root, args)
    try:
        initial = {
            "states": episode["states"][frame_index],
            "model": episode["model_xml"],
            "ep_meta": json.dumps(episode["episode_meta"]),
        }
        reset_to(env, initial)
        print(
            f"episode={episode_index} frame={frame_index} "
            f"env={type(env).__name__}"
        )
        print("movable objects:")
        for name, obj in sorted(getattr(env, "objects", {}).items()):
            joints = getattr(obj, "joints", None) or []
            if not joints:
                print(f"  {name}: no joint")
                continue
            joint = str(joints[0])
            qpos = np.asarray(env.sim.data.get_joint_qpos(joint))
            print(f"  {name}: joint={joint} qpos_shape={tuple(qpos.shape)} qpos={qpos.tolist()}")
        print("articulated joints:")
        joint_types = {0: "free", 1: "ball", 2: "slide", 3: "hinge"}
        for index in range(env.sim.model.njnt):
            name = env.sim.model.joint_id2name(index)
            qpos = np.asarray(env.sim.data.get_joint_qpos(name))
            if qpos.shape != (7,):
                joint_type = joint_types.get(int(env.sim.model.jnt_type[index]), "unknown")
                print(
                    f"  {name}: type={joint_type} qpos_shape={tuple(qpos.shape)} "
                    f"qpos={qpos.tolist()}"
                )
    finally:
        env.close()


def _apply_free_object_pose(
    env: Any,
    args: argparse.Namespace,
) -> dict[str, Any]:
    if not args.object_name:
        raise ValueError("--object-name is required for a pose-based disturbance.")
    joint_name, before_qpos, body_id = _object_pose(env, args.object_name)
    before_qpos = before_qpos.copy()
    position = before_qpos[:3].copy()
    quaternion = _normalize_quat_wxyz(before_qpos[3:7])

    if args.remove_object:
        position = np.array([10.0, 10.0, 10.0], dtype=np.float64)
        quaternion = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float64)
    elif args.absolute_position is not None:
        position = np.asarray(args.absolute_position, dtype=np.float64)
    else:
        position += np.asarray(args.delta_xyz, dtype=np.float64)

    if not args.remove_object:
        if args.absolute_quat_wxyz is not None:
            quaternion = _normalize_quat_wxyz(np.asarray(args.absolute_quat_wxyz))
        elif args.absolute_quat_xyzw is not None:
            xyzw = np.asarray(args.absolute_quat_xyzw, dtype=np.float64)
            quaternion = _normalize_quat_wxyz(xyzw[[3, 0, 1, 2]])
        else:
            delta_rpy = np.asarray(args.delta_rpy_rad, dtype=np.float64)
            quaternion = _quat_mul_wxyz(
                _quat_from_rpy_xyz(*delta_rpy),
                quaternion,
            )

    after_qpos = np.concatenate([position, quaternion])
    env.sim.data.set_joint_qpos(joint_name, after_qpos)
    _zero_joint_velocity(env.sim, joint_name)
    env.sim.forward()
    return {
        "object_name": args.object_name,
        "joint_name": joint_name,
        "body_id": body_id,
        "pose_quat_order": "wxyz",
        "pre_qpos": before_qpos,
        "post_qpos": after_qpos,
        "pre_world_position": before_qpos[:3],
        "post_world_position": after_qpos[:3],
        "position_delta": after_qpos[:3] - before_qpos[:3],
        "pre_world_quaternion_wxyz": before_qpos[3:7],
        "post_world_quaternion_wxyz": after_qpos[3:7],
    }


def _apply_articulated_joint_event(env: Any, args: argparse.Namespace) -> dict[str, Any]:
    if not args.joint_name:
        raise ValueError("--joint-name is required for an articulated-joint event.")
    before = np.asarray(env.sim.data.get_joint_qpos(args.joint_name), dtype=np.float64).copy()
    if before.size != 1:
        raise ValueError(
            f"--joint-name {args.joint_name!r} is not scalar; qpos shape={before.shape}"
        )
    if args.joint_value is not None:
        after_value = float(args.joint_value)
    else:
        after_value = float(before.reshape(-1)[0] + args.joint_delta)
    env.sim.data.set_joint_qpos(args.joint_name, after_value)
    _zero_joint_velocity(env.sim, args.joint_name)
    env.sim.forward()
    return {
        "joint_name": args.joint_name,
        "pre_qpos": before,
        "post_qpos": np.array([after_value], dtype=np.float64),
        "joint_delta": after_value - float(before.reshape(-1)[0]),
    }


def apply_disturbance(env: Any, args: argparse.Namespace) -> dict[str, Any]:
    """Apply a D1-D4 disturbance at the current simulator state."""
    if args.joint_name:
        event = _apply_articulated_joint_event(env, args)
    else:
        event = _apply_free_object_pose(env, args)
    event["event_kind"] = "disturbance"
    event["disturbance_type"] = args.disturbance_type
    event["intervention_frame"] = int(args.intervention_frame)
    event["label_duration"] = int(args.label_duration)
    return event


def _adjust_event_before_object_contact(
    env: Any,
    states: np.ndarray,
    object_name: str,
    requested_frame: int,
    threshold_m: float,
    margin_frames: int,
) -> tuple[int, dict[str, Any]]:
    """Move a D1 event before the recorded EEF first approaches the target.

    The event is still applied at the returned transition index. The distance
    is measured from the simulator's EEF site to the logical RoboCasa object
    body while replaying the recorded states, so grasp/contact timing is based
    on the source demonstration rather than on rendered-video guesses.
    """
    if object_name not in getattr(env, "obj_body_id", {}):
        raise KeyError(f"Object {object_name!r} is not present in env.obj_body_id")
    body_id = int(env.obj_body_id[object_name])
    site_ids: list[int] = []
    for index in range(int(env.sim.model.nsite)):
        name = env.sim.model.site_id2name(index)
        if name and "eef" in name.lower() and "target" not in name.lower():
            site_ids.append(index)
    if not site_ids:
        # PandaOmron versions can expose the EEF as a body instead of a site.
        body_name = "gripper0_right_eef"
        try:
            eef_body_id = int(env.sim.model.body_name2id(body_name))
        except ValueError as exc:
            raise RuntimeError("Could not locate a right EEF site/body for contact timing") from exc
        get_eef = lambda: np.asarray(env.sim.data.body_xpos[eef_body_id])
    else:
        get_eef = lambda: np.mean(
            np.stack([env.sim.data.site_xpos[index] for index in site_ids]), axis=0
        )

    distances: list[float] = []
    for state in states:
        env.sim.set_state_from_flattened(state)
        env.sim.forward()
        target = np.asarray(env.sim.data.body_xpos[body_id])
        distances.append(float(np.linalg.norm(get_eef() - target)))
    contact_candidates = [index for index, distance in enumerate(distances) if distance <= threshold_m]
    first_contact = contact_candidates[0] if contact_candidates else None
    safe_limit = None if first_contact is None else max(1, first_contact - max(0, margin_frames))
    adjusted = requested_frame if safe_limit is None else min(requested_frame, safe_limit)
    if adjusted >= first_contact if first_contact is not None else False:
        raise ValueError(
            f"No valid pre-contact intervention frame: requested={requested_frame}, "
            f"first_contact={first_contact}, margin={margin_frames}"
        )
    return adjusted, {
        "requested_intervention_frame": int(requested_frame),
        "intervention_frame": int(adjusted),
        "first_contact_frame": first_contact,
        "first_contact_distance_m": None if first_contact is None else float(distances[first_contact]),
        "contact_threshold_m": float(threshold_m),
        "contact_margin_frames": int(margin_frames),
        "min_recorded_eef_object_distance_m": float(min(distances)),
    }


def _failure_action_end(transitions: int, start: int, duration: int) -> int:
    return transitions if duration <= 0 else min(transitions, start + duration)


def apply_failure_actions(
    env_actions: np.ndarray,
    lerobot_actions: np.ndarray,
    args: argparse.Namespace,
) -> dict[str, Any]:
    """Inject an execution failure into replay and stored action sequences."""
    transitions = len(env_actions) - 1
    start = int(args.intervention_frame)
    failure_type = str(args.failure_type)
    event: dict[str, Any] = {
        "failure_type": failure_type,
        "action_start_frame": start,
        "action_value_space": "normalized controller command, clipped to [-1, 1]",
    }

    if failure_type == "premature_gripper_release":
        end = _failure_action_end(transitions, start, int(args.release_duration))
        env_actions[start:end, ENV_ACTION_GRIPPER_INDEX] = float(args.release_action)
        lerobot_actions[start:end, LEROBOT_ACTION_GRIPPER_INDEX] = float(
            args.release_action
        )
        event.update(
            {
                "release_action": float(args.release_action),
                "release_duration": int(args.release_duration),
            }
        )
    elif failure_type == "no_gripper_close":
        end = _failure_action_end(transitions, start, int(args.failure_duration))
        env_actions[start:end, ENV_ACTION_GRIPPER_INDEX] = float(args.release_action)
        lerobot_actions[start:end, LEROBOT_ACTION_GRIPPER_INDEX] = float(
            args.release_action
        )
        event.update(
            {
                "forced_gripper_action": float(args.release_action),
                "failure_duration": int(args.failure_duration),
            }
        )
    elif failure_type == "eef_translation_offset":
        end = _failure_action_end(transitions, start, int(args.failure_duration))
        offset = np.asarray(args.eef_translation_offset, dtype=np.float64)
        env_actions[start:end, 0:3] = np.clip(
            env_actions[start:end, 0:3] + offset,
            -1.0,
            1.0,
        )
        lerobot_actions[start:end, 5:8] = np.clip(
            lerobot_actions[start:end, 5:8] + offset,
            -1.0,
            1.0,
        )
        event.update(
            {
                "eef_translation_offset": offset,
                "failure_duration": int(args.failure_duration),
            }
        )
    elif failure_type == "eef_rotation_offset":
        end = _failure_action_end(transitions, start, int(args.failure_duration))
        offset = np.asarray(args.eef_rotation_offset, dtype=np.float64)
        env_actions[start:end, 3:6] = np.clip(
            env_actions[start:end, 3:6] + offset,
            -1.0,
            1.0,
        )
        lerobot_actions[start:end, 8:11] = np.clip(
            lerobot_actions[start:end, 8:11] + offset,
            -1.0,
            1.0,
        )
        event.update(
            {
                "eef_rotation_offset": offset,
                "failure_duration": int(args.failure_duration),
            }
        )
    elif failure_type == "truncate_skill":
        end = transitions
        env_gripper = float(env_actions[start, ENV_ACTION_GRIPPER_INDEX])
        lerobot_gripper = float(lerobot_actions[start, LEROBOT_ACTION_GRIPPER_INDEX])
        env_control_mode = float(env_actions[start, 11])
        lerobot_control_mode = float(lerobot_actions[start, 4])
        env_actions[start:end, 0:6] = 0.0
        env_actions[start:end, 7:11] = 0.0
        env_actions[start:end, ENV_ACTION_GRIPPER_INDEX] = env_gripper
        env_actions[start:end, 11] = env_control_mode
        lerobot_actions[start:end, 0:4] = 0.0
        lerobot_actions[start:end, 5:11] = 0.0
        lerobot_actions[start:end, LEROBOT_ACTION_GRIPPER_INDEX] = lerobot_gripper
        lerobot_actions[start:end, 4] = lerobot_control_mode
        event.update(
            {
                "held_env_gripper_action": env_gripper,
                "held_lerobot_gripper_action": lerobot_gripper,
                "failure_duration": 0,
            }
        )
    else:
        raise ValueError(f"Unsupported failure type: {failure_type}")

    event["action_end_frame_exclusive"] = int(end)
    event["action_transition_count"] = int(end - start)
    return event


def apply_failure_marker(
    env: Any,
    args: argparse.Namespace,
    action_event: dict[str, Any],
) -> dict[str, Any]:
    """Record simulator state and action details at execution-failure onset."""
    observation = env._get_observations(force_update=True)
    event = {
        "event_kind": "failure",
        "intervention_frame": int(args.intervention_frame),
        "label_duration": int(args.label_duration),
        "pre_failure_state": _observation_state(observation),
    }
    event.update(action_event)
    if args.failure_type == "premature_gripper_release":
        event["pre_release_state"] = event["pre_failure_state"]
    if args.object_name:
        try:
            _, qpos, body_id = _object_pose(env, args.object_name)
            event["object_name"] = args.object_name
            event["object_body_id"] = body_id
            event["object_pre_qpos"] = qpos
        except (KeyError, ValueError):
            if not args.allow_missing_object:
                raise
    return event


def _write_string(h5: h5py.File, name: str, value: Any) -> None:
    dtype = h5py.string_dtype(encoding="utf-8")
    h5.create_dataset(name, data=str(value), dtype=dtype)


def _label_array(
    transitions: int,
    event_frame: int,
    duration: int,
    value: float,
) -> np.ndarray:
    labels = np.zeros(transitions, dtype=np.float32)
    start = max(0, min(event_frame, transitions))
    end = transitions if duration <= 0 else min(transitions, start + duration)
    labels[start:end] = float(value)
    return labels


def _save_hdf5(
    path: Path,
    rgb: np.ndarray,
    state: np.ndarray,
    action: np.ndarray,
    embodied_state: np.ndarray,
    timestamps: np.ndarray,
    disturbance_labels: np.ndarray,
    verification_labels: np.ndarray,
    next_reward: np.ndarray,
    next_done: np.ndarray,
    source_next_reward: np.ndarray,
    source_next_done: np.ndarray,
    subtask_idx: np.ndarray,
    subtask_stage: np.ndarray,
    task_index: np.ndarray,
    metadata: dict[str, Any],
    env_id: str,
    episode_id: str,
    task_name: str,
    source: str,
    source_native_times: np.ndarray | None = None,
    runtime_sim_times: np.ndarray | None = None,
    native_media_records: list[dict[str, Any]] | None = None,
) -> None:
    frames = int(rgb.shape[0])
    transitions = frames - 1
    expected_frame_arrays = {
        "state": state,
        "timestamps": timestamps,
        "next.reward": next_reward,
        "next.done": next_done,
        "source_next.reward": source_next_reward,
        "source_next.done": source_next_done,
        "subtask_idx": subtask_idx,
        "annotation.human.subtask_stage": subtask_stage,
        "task_index": task_index,
    }
    expected_transition_arrays = {
        "action": action,
        "embodied_state": embodied_state,
        "disturbance_labels": disturbance_labels,
        "verification_labels": verification_labels,
    }
    for name, values in (("source_native_time", source_native_times),
                         ("runtime_sim_time", runtime_sim_times)):
        if values is not None:
            expected_frame_arrays[name] = values
    for name, values in expected_frame_arrays.items():
        if len(values) != frames:
            raise ValueError(f"{name} length {len(values)} != RGB frame count {frames}")
    for name, values in expected_transition_arrays.items():
        if len(values) != transitions:
            raise ValueError(f"{name} length {len(values)} != transition count {transitions}")
    if action.shape != (transitions, 12):
        raise ValueError(f"action must be [{transitions},12], got {action.shape}")
    if embodied_state.shape != (transitions, 26):
        raise ValueError(
            f"embodied_state must be [{transitions},26], got {embodied_state.shape}"
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    with staged_hdf5(path, rgb) as h5:
        if not isinstance(rgb, StreamingRGB):
            h5.create_dataset("rgb", data=rgb, dtype="uint8", compression="gzip")
        if native_media_records is not None:
            from rpcl_native256_media_v1 import write_media_records
            write_media_records(h5,native_media_records)
        h5.create_dataset("state", data=state, dtype="float32", compression="gzip")
        h5.create_dataset("action", data=action, dtype="float32", compression="gzip")
        h5.create_dataset(
            "embodied_state",
            data=embodied_state,
            dtype="float32",
            compression="gzip",
        )
        h5.create_dataset("timestamps", data=timestamps, dtype="float64")
        h5.create_dataset("source_frame_index", data=np.arange(frames), dtype="int64")
        if source_native_times is not None:
            h5.create_dataset("source_native_time", data=source_native_times, dtype="float64")
        if runtime_sim_times is not None:
            h5.create_dataset("runtime_sim_time", data=runtime_sim_times, dtype="float64")
        h5.create_dataset("disturbance_labels", data=disturbance_labels)
        h5.create_dataset("disturbance_label", data=disturbance_labels)
        h5.create_dataset("verification_labels", data=verification_labels)
        h5.create_dataset("verification_label", data=verification_labels)
        h5.create_dataset("ready_to_verify_labels", data=verification_labels)
        h5.create_dataset("ready_to_verify_label", data=verification_labels)
        h5.create_dataset("next.reward", data=next_reward, dtype="float32")
        h5.create_dataset("next.done", data=next_done, dtype="bool")
        h5.create_dataset("source_next.reward", data=source_next_reward, dtype="float32")
        h5.create_dataset("source_next.done", data=source_next_done, dtype="bool")
        # next.* is frame-aligned for compatibility, but only F-1 outgoing
        # transitions exist. The final frame must never inherit Source success.
        runtime_result_valid = np.ones(frames, dtype=bool)
        runtime_result_valid[-1] = False
        h5.create_dataset("runtime_result_valid", data=runtime_result_valid, dtype="bool")
        # Legacy event-interval arrays remain inspectable; no scientific onset
        # protocol or background-negative eligibility is inferred from them.
        h5.create_dataset("disturbance_supervision_valid",
                          data=np.zeros(transitions, dtype=bool), dtype="bool")
        h5.create_dataset("subtask_idx", data=subtask_idx, dtype="int64")
        h5.create_dataset("annotation.human.subtask_stage", data=subtask_stage, dtype="int64")
        h5.create_dataset("task_index", data=task_index, dtype="int64")
        _write_string(h5, "env_id", env_id)
        _write_string(h5, "episode_id", episode_id)
        _write_string(h5, "subtask_id", task_name)
        _write_string(h5, "task_name", task_name)
        _write_string(h5, "source", source)
        _write_string(h5, "camera_name", metadata["camera_name"])
        _write_string(h5, "metadata_json", json.dumps(metadata, default=_json_default, ensure_ascii=False))
        h5.attrs["schema_version"] = SCHEMA_VERSION
        h5.attrs["stage_b_event_schema"] = SCHEMA_VERSION
        h5.attrs["disturbance_supervision_status"] = "PENDING_SCIENTIFIC_LABEL_PROTOCOL"
        h5.attrs["training_release_eligible"] = False


def _render_frame(env: Any, args: argparse.Namespace) -> np.ndarray:
    return np.asarray(
        env.sim.render(
            height=int(args.output_height),
            width=int(args.output_width),
            camera_name=args.camera,
        )[::-1],
        dtype=np.uint8,
    )


def replay_and_inject(
    root: Path,
    episode_index: int,
    args: argparse.Namespace,
    mode: str,
) -> dict[str, Any]:
    """Replay one episode, inject one event, and save a labeled RPCL HDF5."""
    episode = _load_episode(root, episode_index)
    dataframe = episode["dataframe"]
    states = episode["states"]
    env_actions = episode["env_actions"].copy()
    lerobot_actions = episode["lerobot_actions"].copy()
    frame_count = len(dataframe)
    transitions = frame_count - 1
    native_media = getattr(args,'native_media_contract',None)
    if mode == 'disturbance' and not getattr(args,'prefix_only',False):
        if native_media is None:
            raise ValueError('FROZEN_NATIVE256_MEDIA_BINDING_REQUIRED_FOR_NEW_FULL')
        from rpcl_native256_media_v1 import load_frozen_media_contract
        if (native_media != load_frozen_media_contract(args.native_media_binding)
                or native_media['frames'] != frame_count or native_media['camera'] != args.camera):
            raise ValueError('FROZEN_NATIVE256_SOURCE_CAMERA_FRAME_SCOPE_CHANGED')
        if ((int(args.output_height),int(args.output_width)) != (368,640)
                or args.no_rgb or int(getattr(args,'video_skip',1)) != 1):
            raise ValueError('COMPLETE_NATIVE256_AND_CANONICAL_MEDIA_REQUIRED')
    requested_intervention_frame = int(args.intervention_frame)
    intervention_frame = requested_intervention_frame
    if not 0 <= intervention_frame < transitions:
        raise ValueError(
            f"intervention_frame must be in [0, {transitions - 1}], got {intervention_frame}"
        )

    protocol_v2 = None
    if mode == "disturbance":
        from rpcl_generation_v2 import preflight
        protocol_v2 = preflight(root, episode_index, episode, args)
        intervention_frame = int(args.intervention_frame)
        requested_intervention_frame = intervention_frame

    dataset_meta = _load_dataset_meta(root)
    expected_env_id = str(dataset_meta["env_args"]["env_name"])
    output_dir = Path(args.output_dir) / expected_env_id
    output_path = output_dir / f"episode_{episode_index:06d}.hdf5"
    video_path = None
    if args.video_dir is not None:
        video_path = (
            Path(args.video_dir)
            / f"{expected_env_id}_episode_{episode_index:06d}.mp4"
        )
    existing_outputs = [
        path
        for path in (output_path, video_path)
        if path is not None and path.exists()
    ]
    if existing_outputs and not args.overwrite:
        raise FileExistsError(
            "Output exists, pass --overwrite to replace: "
            + ", ".join(str(path) for path in existing_outputs)
        )

    action_event: dict[str, Any] | None = None
    if mode == "failure":
        action_event = apply_failure_actions(env_actions, lerobot_actions, args)

    phase_start = time.perf_counter()
    io_timing = {"render_s": 0.0, "physics_step_s": 0.0}
    timing_path = output_path.with_suffix(".production_io.json")
    evidence = None
    if protocol_v2:
        from rpcl_runtime_evidence import RuntimeEvidence
        evidence = RuntimeEvidence(output_path, protocol_v2, args, frame_count)
        protocol_v2["execution_id"] = evidence.contract["execution_id"]
        protocol_v2["test_contract_sha256"] = evidence.contract_sha256
    rollout_id = (evidence.contract["execution_id"] if evidence
                  else f"{expected_env_id}_episode_{episode_index:06d}")
    env = None
    video_writer = None
    output_rgb = None
    from contextlib import ExitStack
    execution_context = ExitStack()
    try:
        if evidence:
            execution_context.enter_context(evidence.seeded_execution())
            args.rpcl_simulation_seed = evidence.contract.get("simulation_seed")
        env, env_args = _make_env(root, args)
        initial = {
            "states": states[0],
            "model": episode["model_xml"],
            "ep_meta": json.dumps(episode["episode_meta"]),
        }
        reset_to(env, initial)
        cadence = getattr(args, "execution_cadence", None)
        if cadence is not None:
            from rpcl_native_cadence import cadence_plan, step_native_interval
            actual_cadence = cadence_plan(states[:,0], float(env.sim.model.opt.timestep))
            if actual_cadence != cadence or evidence is None:
                raise ValueError("RUNTIME_SOURCE_CADENCE_MISMATCH")
            protocol_v2["execution_cadence"] = cadence
            if evidence.contract.get("execution_cadence") != cadence:
                raise ValueError("CADENCE_CONTRACT_MISMATCH")

        contact_timing: dict[str, Any] | None = None
        if mode == "disturbance" and bool(getattr(args, "before_contact", False)):
            if not args.object_name:
                raise ValueError("--before-contact requires --object-name")
            intervention_frame, contact_timing = _adjust_event_before_object_contact(
                env,
                states,
                args.object_name,
                requested_intervention_frame,
                float(getattr(args, "contact_threshold_m", 0.12)),
                int(getattr(args, "contact_margin_frames", 5)),
            )
            # All downstream injection, event metadata, and transition labels
            # must use the adjusted frame; retain the requested frame only in
            # contact_timing for auditability.
            args.intervention_frame = intervention_frame
            if protocol_v2 and intervention_frame != protocol_v2["injection_transition"]:
                raise ValueError("V2_CERTIFIED_EVENT_MUST_NOT_MOVE")
            # Restore the initial state after the timing scan.
            reset_to(env, initial)

        output_states: list[np.ndarray] = []
        runtime_sim_times: list[float] = []
        native_media_records: list[dict[str,Any]] = []
        io_timing["environment_initialization_s"] = time.perf_counter()-phase_start
        output_rgb = StreamingRGB(output_path, frame_count, int(args.output_height), int(args.output_width),
            **({'native_height':256,'native_width':256} if native_media is not None else {}))
        rewards = np.zeros(frame_count, dtype=np.float32)
        dones = np.zeros(frame_count, dtype=bool)
        event_metadata: dict[str, Any] | None = None
        replay_errors: list[float] = []
        tracked_object_qpos: list[np.ndarray] = []
        d3_trace: list[dict[str, Any]] = []

        # Encode required MP4 from committed RGB after closing the simulator.

        for frame_index in range(frame_count):
            if cadence is not None:
                if abs(float(env.sim.data.time)-float(states[frame_index,0])) > 1e-9:
                    raise ValueError("NATIVE_SOURCE_CLOCK_MISMATCH")
                evidence.log({"clock_mapping":dict(frame=frame_index,
                    source_native_time=float(states[frame_index,0]),
                    parquet_rgb_time=float(episode["dataframe"]["timestamp"].iloc[frame_index]),
                    sim_time=float(env.sim.data.time))})
            if evidence is None and 0 < frame_index <= intervention_frame:
                # Anchor the nominal prefix to the recorded demonstration. Pure
                # open-loop replay accumulates controller/simulator drift before
                # the requested event and can inject into the wrong physical state.
                env.sim.set_state_from_flattened(states[frame_index])
                env.sim.forward()
            observation = env._get_observations(force_update=True)
            output_states.append(_observation_state(observation))
            runtime_sim_times.append(float(env.sim.data.time))
            if evidence:
                evidence.observe(env, frame_index, frame_index == 0,
                                 env_actions[frame_index] if frame_index < transitions else None)
            if mode == "disturbance" and bool(getattr(args, "d3_diagnostics", False)) and args.object_name and frame_index > intervention_frame:
                try:
                    _, object_qpos, object_body_id = _object_pose(env, args.object_name)
                    contact_flags = _d3_contact_flags(env, object_body_id)
                    d3_trace.append({
                        "frame": int(frame_index),
                        "object_position": np.asarray(object_qpos[:3], dtype=np.float64).copy(),
                        "eef_position": _eef_position_for_diagnostics(env),
                        "gripper_action": float(env_actions[frame_index, ENV_ACTION_GRIPPER_INDEX]),
                        **contact_flags,
                    })
                except (KeyError, ValueError, RuntimeError):
                    d3_trace.append({
                        "frame": int(frame_index),
                        "object_position": None,
                        "eef_position": None,
                        "gripper_action": float(env_actions[frame_index, ENV_ACTION_GRIPPER_INDEX]),
                        "gripper_contact": False,
                        "robot_link_contact": False,
                        "non_robot_contact": False,
                        "other_body_names": [],
                    })
            if mode == "failure" and args.object_name:
                try:
                    tracked_object_qpos.append(_object_pose(env, args.object_name)[1])
                except (KeyError, ValueError):
                    if not args.allow_missing_object:
                        raise
            if not args.no_rgb:
                render_start = time.perf_counter()
                if native_media is not None:
                    from rpcl_native256_media_v1 import render_sample
                    native,rgb,media_record = render_sample(env,args.camera,frame_index,
                        float(states[frame_index,0]),float(dataframe['timestamp'].iloc[frame_index]),
                        native_media['render']['fps'],frame_index if frame_index<transitions else -1,
                        roles=args.native_media_roles,
                        capture_roles=intervention_frame-8<=frame_index<intervention_frame+9,
                        qa_sink=output_rgb.append_qa)
                    media_record['sampling_phase'] = ('FRAME_E_PRE_INJECTION' if frame_index==intervention_frame
                        else 'POST_INJECTION_CONTROL_BOUNDARY' if frame_index>intervention_frame
                        else 'NOMINAL_PREFIX_CONTROL_BOUNDARY')
                    native_media_records.append(media_record)
                else:
                    rgb = _render_frame(env, args)
                io_timing["render_s"] += time.perf_counter()-render_start
                if native_media is not None:
                    output_rgb.append_media(native,rgb)
                else:
                    output_rgb.append(rgb)
                if frame_index % 25 == 0 or frame_index == frame_count-1:
                    timing_path.write_text(json.dumps({**io_timing, "phase": "replay", "frames_written": output_rgb.count, "total_frames": frame_count, "rgb_write_s": output_rgb.write_seconds}, indent=2))

            if frame_index <= intervention_frame:
                replay_errors.append(
                    float(np.linalg.norm(env.sim.get_state().flatten() - states[frame_index]))
                )

            if frame_index < transitions:
                if frame_index == intervention_frame:
                    if mode == "disturbance":
                        if evidence:
                            evidence.reference_components(env, states[frame_index])
                            evidence.before_injection(env, replay_errors[-1])
                            if getattr(args, "prefix_only", False):
                                if evidence.contract.get("prefix_only") is not True:
                                    raise ValueError("PREFIX_CONTRACT_MISMATCH")
                                evidence.log({"prefix_pass":dict(frame=frame_index,
                                    source_state_l2=replay_errors[-1],injection_executed=False)})
                                return dict(status="PREFIX_VALIDATED",frames=frame_index+1,
                                    event_transition=frame_index,source_state_l2=replay_errors[-1],
                                    injection_executed=False)
                        event_metadata = apply_disturbance(env, args)
                        if evidence:
                            evidence.injection(event_metadata, env)
                        event_metadata["intervention_frame"] = int(intervention_frame)
                        if contact_timing is not None:
                            event_metadata["contact_timing"] = contact_timing
                    else:
                        assert action_event is not None
                        event_metadata = apply_failure_marker(env, args, action_event)
                step_start = time.perf_counter()
                if cadence is None:
                    _, reward, done, _ = env.step(env_actions[frame_index])
                else:
                    result, step_evidence = step_native_interval(env,env_actions[frame_index],
                        cadence["interval_substeps"][frame_index],cadence["native_timestep"])
                    evidence.log({"cadence_step":dict(frame=frame_index,**step_evidence)})
                    _, reward, done, _ = result
                io_timing["physics_step_s"] += time.perf_counter()-step_start
                rewards[frame_index] = float(reward)
                dones[frame_index] = bool(done)

        if event_metadata is None:
            raise RuntimeError("Event was not injected.")
        if mode == "disturbance" and bool(getattr(args, "d3_diagnostics", False)):
            post_trace = [row for row in d3_trace if row["frame"] > intervention_frame]
            injected = np.asarray(event_metadata["post_world_position"], dtype=np.float64)
            valid_trace = [row for row in post_trace if row["object_position"] is not None]
            object_positions = (
                np.stack([np.asarray(row["object_position"], dtype=np.float64) for row in valid_trace])
                if valid_trace else np.empty((0, 3), dtype=np.float64)
            )
            eef_positions = (
                np.stack([np.asarray(row["eef_position"], dtype=np.float64) for row in valid_trace])
                if valid_trace else np.empty((0, 3), dtype=np.float64)
            )
            object_displacements = (
                np.linalg.norm(object_positions - injected.reshape(1, 3), axis=1)
                if len(object_positions) else np.empty(0)
            )
            eef_distances = (
                np.linalg.norm(object_positions - eef_positions, axis=1)
                if len(object_positions) else np.empty(0)
            )
            gripper_frames = [row["frame"] for row in post_trace if row["gripper_contact"]]
            robot_frames = [row["frame"] for row in post_trace if row["robot_link_contact"]]
            non_robot_frames = [row["frame"] for row in post_trace if row["non_robot_contact"]]
            gripper_contact = bool(gripper_frames)
            min_eef_distance = float(eef_distances.min()) if len(eef_distances) else None
            max_object_displacement = float(object_displacements.max()) if len(object_displacements) else 0.0
            # Contact alone is not a failure: D3 allows a brief bump or push.
            # Call it a sustained carry only when a contiguous gripper-contact
            # segment also shows the object and EEF translating together while
            # maintaining a nearly constant relative position.
            contact_rows = [row for row in post_trace if row["gripper_contact"]
                            and row["object_position"] is not None and row["eef_position"] is not None]
            contact_segments: list[list[dict[str, Any]]] = []
            for row in contact_rows:
                if (not contact_segments or row["frame"] > contact_segments[-1][-1]["frame"] + 1):
                    contact_segments.append([row])
                else:
                    contact_segments[-1].append(row)
            carry_segments: list[dict[str, Any]] = []
            segment_checks: list[dict[str, Any]] = []
            for segment in contact_segments:
                obj = np.stack([np.asarray(row["object_position"], dtype=np.float64) for row in segment])
                eef = np.stack([np.asarray(row["eef_position"], dtype=np.float64) for row in segment])
                relative = obj - eef
                obj_travel = float(np.linalg.norm(obj[-1] - obj[0])) if len(segment) > 1 else 0.0
                eef_travel = float(np.linalg.norm(eef[-1] - eef[0])) if len(segment) > 1 else 0.0
                rel_std = float(np.linalg.norm(np.std(relative, axis=0))) if len(segment) > 1 else 0.0
                cosine = None
                ratio = None
                if obj_travel > 1e-6 and eef_travel > 1e-6:
                    obj_delta, eef_delta = obj[-1] - obj[0], eef[-1] - eef[0]
                    cosine = float(np.dot(obj_delta, eef_delta) / (obj_travel * eef_travel))
                    ratio = obj_travel / eef_travel
                checks = {
                    "start_frame": int(segment[0]["frame"]),
                    "end_frame": int(segment[-1]["frame"]),
                    "contact_frames": len(segment),
                    "object_travel_m": obj_travel,
                    "eef_travel_m": eef_travel,
                    "relative_position_std_m": rel_std,
                    "motion_direction_cosine": cosine,
                    "object_to_eef_travel_ratio": ratio,
                }
                segment_checks.append(checks)
                if (len(segment) >= 8 and obj_travel >= 0.03 and eef_travel >= 0.04
                        and rel_std <= 0.025 and cosine is not None and cosine >= 0.85
                        and ratio is not None and 0.70 <= ratio <= 1.30):
                    carry_segments.append(checks)
            sustained_carry = bool(carry_segments)
            if sustained_carry:
                classification = "SUSTAINED_CARRY"
            elif gripper_contact and any(len(segment) >= 4 for segment in contact_segments):
                classification = "REVIEW_REQUIRED"
            elif gripper_contact:
                classification = "TRANSIENT_CONTACT"
            elif robot_frames or non_robot_frames:
                classification = "PUSH_OR_BUMP"
            else:
                classification = "NO_CONTACT"
            event_metadata["d3_diagnostics"] = {
                "phase": getattr(args, "d3_phase", None),
                "estimated_grasp_frame": getattr(args, "d3_grasp_frame", None),
                "local_eef_direction": getattr(args, "d3_local_direction", None),
                "lateral_direction": getattr(args, "d3_lateral_direction", None),
                "lateral_offset_m": getattr(args, "d3_lateral_offset_m", None),
                "event_gripper_action": float(env_actions[intervention_frame, ENV_ACTION_GRIPPER_INDEX]),
                "grasp_gripper_action": (
                    None if getattr(args, "d3_grasp_frame", None) is None
                    else float(env_actions[int(args.d3_grasp_frame), ENV_ACTION_GRIPPER_INDEX])
                ),
                "post_event_gripper_contact_frames": gripper_frames,
                "post_event_robot_contact_frames": robot_frames,
                "post_event_non_robot_contact_frames": non_robot_frames,
                "min_post_event_object_eef_distance_m": min_eef_distance,
                "max_post_event_object_displacement_m": max_object_displacement,
                "gripper_contact_segments": segment_checks,
                "sustained_carry_segments": carry_segments,
                "sustained_carry": sustained_carry,
                "classification": classification,
                "heuristic_note": "Contact alone is accepted. SUSTAINED_CARRY requires >=8 contiguous gripper-contact frames, >=3cm object and >=4cm EEF travel, stable relative position, aligned motion, and similar travel magnitudes. REVIEW_REQUIRED is not auto-rejected.",
            }
        if video_writer is not None:
            video_writer.close()
            video_writer = None

        output_state_array = np.stack(output_states).astype(np.float32)
        if args.no_rgb:
            raise ValueError(
                "--no-rgb cannot be used for RPCL training HDF5 because online feature "
                "extraction requires RGB. Use it only after adapting the storage format."
            )
        rgb_array = output_rgb  # No full-episode RGB list/stack/astype copies.
        if mode == "failure":
            action_end_frame = min(
                frame_count - 1,
                int(event_metadata["action_end_frame_exclusive"]),
            )
            event_metadata["post_action_frame"] = action_end_frame
            event_metadata["pre_failure_gripper_qpos"] = output_state_array[
                intervention_frame, 14:16
            ]
            event_metadata["post_action_gripper_qpos"] = output_state_array[
                action_end_frame, 14:16
            ]
            event_metadata["gripper_qpos_delta_during_action"] = (
                event_metadata["post_action_gripper_qpos"]
                - event_metadata["pre_failure_gripper_qpos"]
            )
            event_metadata["env_action_gripper_index"] = ENV_ACTION_GRIPPER_INDEX
            event_metadata["lerobot_action_gripper_index"] = LEROBOT_ACTION_GRIPPER_INDEX
            if args.object_name and tracked_object_qpos:
                object_pre_qpos = np.asarray(event_metadata["object_pre_qpos"])
                object_post_action_qpos = tracked_object_qpos[action_end_frame]
                object_final_qpos = tracked_object_qpos[-1]
                event_metadata["object_post_action_qpos"] = object_post_action_qpos
                event_metadata["object_final_qpos"] = object_final_qpos
                event_metadata["object_post_action_position_delta"] = (
                    object_post_action_qpos[:3] - object_pre_qpos[:3]
                )
                event_metadata["object_final_position_delta"] = (
                    object_final_qpos[:3] - object_pre_qpos[:3]
                )
        embodied_state, embodied_schema = build_embodied_state_26d(
            output_state_array.astype(np.float64),
            lerobot_actions.astype(np.float64),
        )

        disturbance_labels = np.zeros(transitions, dtype=np.float32)
        verification_labels = np.zeros(transitions, dtype=np.float32)
        if mode == "disturbance":
            disturbance_labels = _label_array(
                transitions,
                intervention_frame,
                int(args.label_duration),
                1.0,
            )
            verification_labels = _label_array(
                transitions,
                intervention_frame,
                int(args.label_duration),
                float(args.verification_label),
            )
        else:
            verification_labels = _label_array(
                transitions,
                intervention_frame,
                int(args.label_duration),
                1.0,
            )

        source_reward = _read_optional_column(
            dataframe, "next.reward", frame_count, np.float32, 0.0
        )
        source_done = _read_optional_column(
            dataframe, "next.done", frame_count, bool, False
        )
        # Preserve the actual env.step result at every executed interval,
        # including the nominal prefix. Source results have separate datasets.
        timestamps = _read_optional_column(
            dataframe, "timestamp", frame_count, np.float64, 0.0
        )
        subtask_idx = _read_optional_column(
            dataframe, "subtask_idx", frame_count, np.int64, -1
        )
        verification_protocol = getattr(args, "verification_protocol", None)
        if verification_protocol is not None:
            from rpcl_verification_tail import verification_tail

            verification_labels = verification_tail(verification_protocol, subtask_idx)
        subtask_stage = _read_optional_column(
            dataframe,
            "annotation.human.subtask_stage",
            frame_count,
            np.int64,
            -1,
        )
        task_index = _read_optional_column(
            dataframe, "task_index", frame_count, np.int64, -1
        )
        # The final frame has no outgoing action/result. Its zero placeholders
        # are explicitly invalidated by runtime_result_valid in _save_hdf5.

        task_name = str(
            episode["episode_meta"].get("tasks", [f"episode_{episode_index:06d}"])[0]
        )
        env_id = str(env_args["env_name"])
        if env_id != expected_env_id:
            raise RuntimeError(
                f"Dataset metadata env_name changed during replay: {expected_env_id} -> {env_id}"
            )
        metadata = {
            "generation_protocol_v2": protocol_v2,
            "schema_version": SCHEMA_VERSION,
            "event": event_metadata,
            "env_id": env_id,
            "environment_class": env_id,
            "episode_id": rollout_id,
            "source_episode_id": f"{env_id}_episode_{episode_index:06d}",
            "source_dataset_root": str(root),
            "source_parquet_path": episode["parquet_path"],
            "source_episode_index": episode_index,
            "source": args.source,
            "camera_name": args.camera,
            "output_height": int(args.output_height),
            "output_width": int(args.output_width),
            "env_args": env_args,
            "episode_metadata": episode["episode_meta"],
            "embodied_schema": embodied_schema,
            "action_schema": {
                "stored_hdf5_action": LEROBOT_ACTION_SCHEMA,
                "simulator_replay_action": ENV_ACTION_SCHEMA,
            },
            "label_schema": {
                "disturbance_positive": "legacy generator interval; NOT approved onset supervision",
                "disturbance_supervision_status": "PENDING_SCIENTIFIC_LABEL_PROTOCOL",
                "validity_dataset": "disturbance_supervision_valid",
                "zero_values_are_verified_negatives": False,
                "verification_positive": (
                    verification_protocol or "event interval for failure mode; configurable for disturbance mode"
                ),
                "label_alignment": "transition index; event at frame t labels transition t -> t+1",
            },
            "runtime_result_semantics": {
                "next.reward_and_next.done": "actual native interval result for executed transition t -> t+1",
                "source_results": "source_next.reward and source_next.done; nominal reference only",
                "validity_dataset": "runtime_result_valid",
                "final_frame": "NO_OUTGOING_TRANSITION_UNKNOWN",
                "task_success": "NOT_INFERRED_FROM_SOURCE_OR_DONE",
            },
            "disturbance_event_evidence": {
                "intervention_transition": int(intervention_frame),
                "physical_onset": None,
                "visible_onset": None,
                "effect_duration": None,
                "ignore_interval": None,
                "status": "PENDING_EVIDENCE_REVIEW",
                "legacy_label_duration_is_intervention_duration": False,
            },
            "media_representation": {
                "kind": "disturbed_direct_simulator_render",
                "camera": args.camera,
                "shape_hwc": [int(args.output_height), int(args.output_width), 3],
                "in_export_resize_or_letterbox": "NONE_DIRECT_RENDER",
                "official_source_media_equivalence": "NOT_ESTABLISHED_BY_FRAME_COUNT_OR_SHAPE",
                "source_media_and_model_input_mapping": "REQUIRES_INDEPENDENT_PROVENANCE",
            },
            "clock_mapping": {
                "timestamps": "official Source Parquet timestamps; not the simulator clock",
                "source_native_time": "official states[:,0], frame-aligned",
                "runtime_sim_time": "actual env.sim.data.time at each rendered frame",
                "source_frame_index": "official native Action/state frame index",
                "native_time_to_official_media_pts": "REQUIRES_INDEPENDENT_VALIDATION",
            },
            "replay": {
                "mode": ("single_initial_reset_then_open_loop" if evidence
                         else "recorded_state_prefix_then_open_loop_actions"),
                "recorded_state_prefix_end_frame": None if evidence else intervention_frame,
                "max_pre_event_state_error_l2": max(replay_errors, default=0.0),
                "mean_pre_event_state_error_l2": (
                    float(np.mean(replay_errors)) if replay_errors else 0.0
                ),
            },
            "notes": [
                "The source episode is never modified.",
                "MuJoCo free-joint pose uses world position and wxyz quaternion.",
                "The event is applied after frame t and before transition t -> t+1.",
            ],
        }
        if native_media is not None:
            from rpcl_native256_media_v1 import media_contract
            metadata['media_representation']=media_contract(args.camera,native_media['render']['fps'])
            metadata['native_media_contract_binding']=args.native_media_binding
            metadata['native_media_frozen_contract']=native_media
            metadata['media_sampling_phase']={
                'frame_E':'RENDERED_BEFORE_TRANSITION_E_INJECTION',
                'first_post_injection_control_boundary_frame':intervention_frame+1,
                'visible_or_physical_onset':'PENDING_NOT_INFERRED_FROM_CAPTURE_PHASE'}
        # Keep the full episode and exactly the original transition alignment.
        effective_duration = (transitions-intervention_frame if int(args.label_duration) <= 0
                              else min(int(args.label_duration), transitions-intervention_frame))
        metadata["requested_label_duration_transitions"] = int(args.label_duration)
        metadata["effective_label_duration_transitions"] = effective_duration
        event_metadata["requested_label_duration"] = int(args.label_duration)
        event_metadata["effective_label_duration"] = effective_duration
        env.close()
        env = None
        finalize_start = time.perf_counter()
        if evidence:
            evidence.check()
        _save_hdf5(
            path=output_path,
            rgb=rgb_array,
            state=output_state_array,
            action=lerobot_actions[:transitions].astype(np.float32),
            embodied_state=embodied_state.astype(np.float32),
            timestamps=timestamps,
            source_native_times=states[:frame_count, 0],
            runtime_sim_times=np.asarray(runtime_sim_times, dtype=np.float64),
            native_media_records=native_media_records if native_media is not None else None,
            disturbance_labels=disturbance_labels,
            verification_labels=verification_labels,
            next_reward=rewards,
            next_done=dones,
            source_next_reward=source_reward,
            source_next_done=source_done,
            subtask_idx=subtask_idx,
            subtask_stage=subtask_stage,
            task_index=task_index,
            metadata=metadata,
            env_id=env_id,
            episode_id=rollout_id,
            task_name=task_name,
            source=args.source,
        )
        if evidence:
            evidence.finish()
        io_timing["hdf5_finalize_s"] = time.perf_counter()-finalize_start
        io_timing["rgb_write_s"] = output_rgb.write_seconds
        io_timing["frames_written"] = output_rgb.count
        io_timing["hdf5_complete"] = True
        timing_path.write_text(json.dumps({**io_timing, "phase": "video_pending"}, indent=2))
        if video_path is not None:
            io_timing["video"] = encode_video_from_hdf5(output_path, video_path, args.video_fps, args.video_skip)
        io_timing["elapsed_s"] = time.perf_counter()-phase_start
        timing_path.write_text(json.dumps({**io_timing, "phase": "complete"}, indent=2))
        return {
            "status": "generated",
            "episode_index": episode_index,
            "output_path": str(output_path),
            "env_id": env_id,
            "frames": frame_count,
            "transitions": transitions,
            "disturbance_positive": int(disturbance_labels.sum()),
            "verification_positive": int(verification_labels.sum()),
            "video_path": None if video_path is None else str(video_path),
            "event": event_metadata,
        }
    except Exception as exc:
        if evidence:
            evidence.log({"failure": type(exc).__name__, "detail": str(exc)})
        raise
    finally:
        execution_context.close()
        if video_writer is not None:
            video_writer.close()
        if isinstance(output_rgb, StreamingRGB):
            output_rgb.close()
        if env is not None:
            env.close()


def generate_manifest(
    output_dir: Path,
    reports: Iterable[dict[str, Any]],
    dataset_name: str,
) -> Path:
    """Write a simple all-sequence manifest for generated event HDF5 files."""
    entries = []
    for report in reports:
        if report.get("status") != "generated":
            continue
        path = Path(report["output_path"])
        entries.append(
            {
                "sequence_id": path.stem,
                "episode_id": path.stem,
                "source_episode_id": path.stem,
                "env_id": report["env_id"],
                "environment_class": report["env_id"],
                "task_slug": report["env_id"],
                "subtask_id": path.stem,
                "hdf5_path": str(path),
                "path": str(path),
                "frames": report["frames"],
                "transitions": report["transitions"],
                "disturbance_positive": report["disturbance_positive"],
                "verification_positive": report["verification_positive"],
            }
        )
    payload = {
        "schema_version": "rpcl_stage_b_event_manifest_v2",
        "dataset_name": dataset_name,
        "split": "unsplit",
        "num_sequences": len(entries),
        "entries": entries,
        "sequences": entries,
    }
    path = output_dir / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def add_shared_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--lerobot-root",
        type=Path,
        required=True,
        help="Official RoboCasa LeRobot root containing meta/, data/, videos/, extras/.",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--episode-index", type=int, action="append")
    parser.add_argument("--max-episodes", type=int)
    parser.add_argument(
        "--intervention-frame",
        type=int,
        default=None,
        help="注入 transition 的帧索引；--list-objects 时可省略。",
    )
    parser.add_argument(
        "--label-duration",
        type=int,
        default=16,
        help="Positive transition count; <=0 labels from intervention to episode end.",
    )
    parser.add_argument("--camera", default="robot0_agentview_right")
    parser.add_argument("--output-height", type=int, default=368)
    parser.add_argument("--output-width", type=int, default=640)
    parser.add_argument("--render-gpu-device-id", type=int, default=None)
    parser.add_argument("--video-dir", type=Path)
    parser.add_argument("--video-skip", type=int, default=1)
    parser.add_argument("--video-fps", type=float, default=20.0)
    parser.add_argument("--source", default="synthetic")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="允许覆盖已有的 episode HDF5；默认遇到已有输出时直接报错。",
    )
    parser.add_argument("--no-rgb", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--list-objects", action="store_true")
    parser.add_argument(
        "--before-contact",
        action="store_true",
        help="For D1 disturbance, shift injection before the recorded EEF approaches the target.",
    )
    parser.add_argument("--contact-threshold-m", type=float, default=0.12)
    parser.add_argument("--contact-margin-frames", type=int, default=5)


def run_cli(args: argparse.Namespace, mode: str) -> int:
    root = args.lerobot_root.expanduser().resolve()
    if not root.exists():
        raise FileNotFoundError(root)
    requested = args.episode_index
    indices = select_episode_indices(root, requested, args.max_episodes)
    if not indices:
        raise ValueError("No episodes selected; check --episode-index/--max-episodes and dataset contents.")
    if args.list_objects:
        list_episode_objects(root, indices[0], args)
        return 0
    if args.intervention_frame is None:
        raise ValueError("生成事件时必须提供 --intervention-frame。")

    reports: list[dict[str, Any]] = []
    for episode_index in indices:
        try:
            reports.append(replay_and_inject(root, episode_index, args, mode))
            print(json.dumps(reports[-1], default=_json_default, ensure_ascii=False), flush=True)
        except Exception as exc:
            report = {
                "status": "failed",
                "episode_index": episode_index,
                "error": f"{type(exc).__name__}: {exc}",
            }
            reports.append(report)
            print(json.dumps(report, ensure_ascii=False), flush=True)
            if not args.skip_failures:
                raise

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "event_generation_report.json").write_text(
        json.dumps(reports, indent=2, default=_json_default, ensure_ascii=False),
        encoding="utf-8",
    )
    manifest_path = generate_manifest(
        output_dir,
        reports,
        dataset_name=f"robocasa_{mode}_synthetic",
    )
    print(f"saved report: {output_dir / 'event_generation_report.json'}")
    print(f"saved manifest: {manifest_path}")
    return 0
