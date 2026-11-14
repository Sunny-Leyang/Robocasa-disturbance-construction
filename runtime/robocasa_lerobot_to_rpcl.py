#!/usr/bin/env python3
"""把 RoboCasa365 LeRobot 数据转换为 RPCL Stage A HDF5 sequence。



conda activate robocasa

CONVERTER=/workspace/data_construction/robocasa_lerobot_to_rpcl.py
SOURCE_ROOT=/data/robocasa/v1.0/pretrain/atomic
OLD_OUTPUT=/data/rpcl/rpcl_stage_a_pickplace_20260824
NEW_OUTPUT=/data/rpcl/rpcl_stage_a_pickplace_20260831
CAMERA=observation.images.robot0_agentview_right

for task in \
  PickPlaceCabinetToCounter \
  PickPlaceCounterToCabinet \
  PickPlaceCounterToSink \
  PickPlaceSinkToCounter \
  PickPlaceStoveToCounter \
  PickPlaceCounterToStove \
  PickPlaceCounterToToasterOven \
  PickPlaceToasterOvenToCounter
do
  python "$CONVERTER" \
    "$SOURCE_ROOT/$task/20250819/lerobot" \
    --output-dir "$OLD_OUTPUT/$task" \
    --report-json "$OLD_OUTPUT/$task/conversion_report.json" \
    --env-id "$task" \
    --camera "$CAMERA" \
    --source human \
    --output-height 368 \
    --output-width 640 \
    --resize-mode letterbox \
    --compression gzip \
    --base-motion-threshold 1e-6 \
    --base-position-drift-threshold 0.005 \
    --base-rotation-drift-threshold 0.005 \
    --overwrite
done

for task in \
  PickPlaceCounterToOven \
  PickPlaceToasterToCounter
do
  python "$CONVERTER" \
    "$SOURCE_ROOT/$task/20250819/lerobot" \
    --output-dir "$NEW_OUTPUT/$task" \
    --report-json "$NEW_OUTPUT/$task/conversion_report.json" \
    --env-id "$task" \
    --camera "$CAMERA" \
    --source human \
    --output-height 368 \
    --output-width 640 \
    --resize-mode letterbox \
    --compression gzip \
    --base-motion-threshold 1e-6 \
    --base-position-drift-threshold 0.005 \
    --base-rotation-drift-threshold 0.005 \
    --overwrite
done

"""






from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any


np: Any = None
pd: Any = None
h5py: Any = None
cv2: Any = None


DEFAULT_CAMERA = "observation.images.robot0_agentview_right"
DEFAULT_OUTPUT_HEIGHT = 368
DEFAULT_OUTPUT_WIDTH = 640
SCHEMA_VERSION = "rpcl_panda_omron_26d_v1"
_ROBOCASA_ENV_PREFIXES = (
    "PickPlace",
    "Open",
    "Close",
    "Turn",
    "Adjust",
    "Navigate",
    "Make",
    "Coffee",
    "Cheesy",
)


def load_required_dependencies() -> None:
    """延迟加载科学计算和 HDF5/视频依赖，让 --help 不依赖运行环境。"""
    global np, pd, h5py, cv2
    try:
        import numpy as _np
        import pandas as _pd
        import h5py as _h5py
    except ModuleNotFoundError as exc:
        missing = exc.name or "numpy/pandas/h5py"
        raise RuntimeError(
            f"Missing Python dependency: {missing}. "
            "Run inside the RoboCasa/RPCL container, or install numpy, pandas, h5py, and a parquet engine."
        ) from exc
    try:
        import cv2 as _cv2
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "Missing Python dependency: opencv-python/cv2. "
            "Video decoding is required for RGB extraction."
        ) from exc
    np = _np
    pd = _pd
    h5py = _h5py
    cv2 = _cv2


def read_json(path: Path) -> Any:
    """读取 JSON 文件。"""
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """读取 JSONL 文件。"""
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_no} invalid JSONL: {exc}") from exc
    return rows


def to_jsonable(value: Any) -> Any:
    """把 Path/numpy 类型转换成 JSON 可写对象。"""
    if isinstance(value, Path):
        return str(value)
    if np is not None and isinstance(value, np.ndarray):
        return value.tolist()
    if np is not None and isinstance(value, np.generic):
        return value.item()
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return str(value)
    return value


def episode_index_from_path(path: Path) -> int | None:
    """从 episode_000000.parquet 中提取 episode index。"""
    stem = path.stem
    if not stem.startswith("episode_"):
        return None
    try:
        return int(stem.split("_", 1)[1])
    except ValueError:
        return None


def collect_episode_parquets(root: Path) -> dict[int, Path]:
    """收集 LeRobot data/ 下的 episode parquet。"""
    out: dict[int, Path] = {}
    for path in sorted((root / "data").rglob("episode_*.parquet")):
        episode_index = episode_index_from_path(path)
        if episode_index is not None and episode_index not in out:
            out[episode_index] = path
    return out


def infer_robocasa_env_id(root: Path) -> str | None:
    """Infer the RoboCasa environment class from an official dataset root."""
    parts = root.parts
    for marker in ("atomic", "composite"):
        if marker in parts:
            marker_index = parts.index(marker)
            if marker_index + 1 < len(parts):
                candidate = parts[marker_index + 1]
                if any(candidate.startswith(prefix) for prefix in _ROBOCASA_ENV_PREFIXES):
                    return candidate
    for part in reversed(parts):
        if any(part.startswith(prefix) for prefix in _ROBOCASA_ENV_PREFIXES):
            return part
    return None


def find_video_path(root: Path, camera: str, episode_index: int, chunks_size: int) -> Path:
    """根据 LeRobot 路径规则找到某个 episode 的相机视频。"""
    episode_chunk = episode_index // max(chunks_size, 1)
    expected = root / "videos" / f"chunk-{episode_chunk:03d}" / camera / f"episode_{episode_index:06d}.mp4"
    if expected.exists():
        return expected
    matches = sorted((root / "videos").rglob(f"{camera}/episode_{episode_index:06d}.mp4"))
    if matches:
        return matches[0]
    raise FileNotFoundError(f"Video not found for episode={episode_index}, camera={camera}, expected={expected}")


def load_tasks(root: Path) -> dict[int, str]:
    """读取 tasks.jsonl，返回 task_index -> natural-language task。"""
    path = root / "meta" / "tasks.jsonl"
    if not path.exists():
        return {}
    tasks: dict[int, str] = {}
    for row in read_jsonl(path):
        if "task_index" in row and "task" in row:
            tasks[int(row["task_index"])] = str(row["task"])
    return tasks


def load_episode_metadata(root: Path) -> dict[int, dict[str, Any]]:
    """读取 episodes.jsonl，返回 episode_index -> metadata。"""
    path = root / "meta" / "episodes.jsonl"
    if not path.exists():
        return {}
    episodes: dict[int, dict[str, Any]] = {}
    for row in read_jsonl(path):
        if "episode_index" in row:
            episodes[int(row["episode_index"])] = row
    return episodes


def ndarray_from_series(series: Any, dtype: str) -> Any:
    """把 parquet object/list 列堆成二维 numpy array。"""
    return np.stack([np.asarray(value, dtype=dtype) for value in series.to_numpy()], axis=0)


def normalize_quat_xyzw(quat: Any, eps: float = 1e-8) -> Any:
    """归一化 xyzw 四元数。"""
    q = np.asarray(quat, dtype=np.float64)
    norm = np.linalg.norm(q, axis=-1, keepdims=True)
    return q / np.clip(norm, eps, None)


def canonicalize_quat_sequence_xyzw(quats: Any) -> Any:
    """处理 q 和 -q 等价导致的相邻帧符号跳变。"""
    q = normalize_quat_xyzw(quats).copy()
    for i in range(1, len(q)):
        if float(np.dot(q[i - 1], q[i])) < 0.0:
            q[i] *= -1.0
    return q


def quat_mul_xyzw(a: Any, b: Any) -> Any:
    """xyzw 四元数乘法。"""
    ax, ay, az, aw = np.moveaxis(a, -1, 0)
    bx, by, bz, bw = np.moveaxis(b, -1, 0)
    return np.stack(
        [
            aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz,
        ],
        axis=-1,
    )


def quat_inv_xyzw(q: Any) -> Any:
    """单位 xyzw 四元数求逆。"""
    out = np.asarray(q, dtype=np.float64).copy()
    out[..., :3] *= -1.0
    return out


def quat_to_matrix_xyzw(q: Any) -> Any:
    """xyzw 四元数转旋转矩阵。"""
    q = normalize_quat_xyzw(q)
    x, y, z, w = np.moveaxis(q, -1, 0)
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    matrix = np.empty(q.shape[:-1] + (3, 3), dtype=np.float64)
    matrix[..., 0, 0] = 1.0 - 2.0 * (yy + zz)
    matrix[..., 0, 1] = 2.0 * (xy - wz)
    matrix[..., 0, 2] = 2.0 * (xz + wy)
    matrix[..., 1, 0] = 2.0 * (xy + wz)
    matrix[..., 1, 1] = 1.0 - 2.0 * (xx + zz)
    matrix[..., 1, 2] = 2.0 * (yz - wx)
    matrix[..., 2, 0] = 2.0 * (xz - wy)
    matrix[..., 2, 1] = 2.0 * (yz + wx)
    matrix[..., 2, 2] = 1.0 - 2.0 * (xx + yy)
    return matrix


def quat_to_rot6d_xyzw(q: Any) -> Any:
    """xyzw 四元数转 rotation-6D，取旋转矩阵前两列。"""
    matrix = quat_to_matrix_xyzw(q)
    first = matrix[..., :, 0]
    second = matrix[..., :, 1]
    return np.concatenate([first, second], axis=-1)


def quat_to_axis_angle_xyzw(q: Any, eps: float = 1e-8) -> Any:
    """xyzw 四元数转 axis-angle 向量。"""
    q = normalize_quat_xyzw(q)
    q = q.copy()
    sign = np.where(q[..., 3:4] < 0.0, -1.0, 1.0)
    q *= sign
    xyz = q[..., :3]
    w = np.clip(q[..., 3], -1.0, 1.0)
    sin_half = np.linalg.norm(xyz, axis=-1)
    angle = 2.0 * np.arctan2(sin_half, w)
    axis = xyz / np.clip(sin_half[..., None], eps, None)
    axis_angle = axis * angle[..., None]
    axis_angle = np.where((sin_half[..., None] < eps), 0.0, axis_angle)
    return axis_angle


def build_embodied_state_26d(state: Any, action: Any) -> tuple[Any, dict[str, Any]]:
    """按 RPCL PandaOmron 26D schema 构造 transition-level embodied_state。"""
    if state.ndim != 2 or state.shape[1] != 16:
        raise ValueError(f"Expected state shape [T,16], got {state.shape}")
    if action.ndim != 2 or action.shape[1] != 12:
        raise ValueError(f"Expected action shape [T,12], got {action.shape}")
    if len(state) < 2:
        raise ValueError("Need at least 2 frames to build one transition.")

    transition_count = len(state) - 1
    action_source = action[:transition_count]
    eef_pos = state[:, 7:10].astype(np.float64)
    eef_quat = canonicalize_quat_sequence_xyzw(state[:, 10:14])
    gripper = state[:, 14:16].astype(np.float64)

    target_pos = eef_pos[1:]
    target_rot6d = quat_to_rot6d_xyzw(eef_quat[1:])
    delta_pos = eef_pos[1:] - eef_pos[:-1]
    rel_quat = quat_mul_xyzw(eef_quat[1:], quat_inv_xyzw(eef_quat[:-1]))
    delta_rot_axis_angle = quat_to_axis_angle_xyzw(rel_quat)
    target_gripper = gripper[1:]
    delta_gripper = gripper[1:] - gripper[:-1]
    action_eef_pos = action_source[:, 5:8].astype(np.float64)
    action_eef_rot = action_source[:, 8:11].astype(np.float64)
    action_gripper = action_source[:, 11:12].astype(np.float64)

    components = [
        target_pos,
        target_rot6d,
        delta_pos,
        delta_rot_axis_angle,
        target_gripper,
        delta_gripper,
        action_eef_pos,
        action_eef_rot,
        action_gripper,
    ]
    embodied = np.concatenate(components, axis=1).astype(np.float32)
    slices = {}
    cursor = 0
    names = [
        "eef_pos_rel_target",
        "eef_rot6d_rel_target",
        "eef_delta_pos",
        "eef_delta_rot_axis_angle",
        "gripper_qpos_target",
        "gripper_delta",
        "action_eef_pos_source",
        "action_eef_rot_source",
        "action_gripper_source",
    ]
    for name, component in zip(names, components):
        end = cursor + component.shape[1]
        slices[name] = {"start": cursor, "end": end}
        cursor = end
    if embodied.shape[1] != 26:
        raise ValueError(f"Expected embodied_state 26D, got {embodied.shape[1]}")
    return embodied, {"schema_version": SCHEMA_VERSION, "slices": slices, "dimension": 26}


def letterbox_frame(frame: Any, output_height: int, output_width: int, pad_value: int = 0) -> tuple[Any, dict[str, Any]]:
    """保持比例 resize 并补边到目标尺寸。"""
    in_height, in_width = frame.shape[:2]
    scale = min(output_width / in_width, output_height / in_height)
    resized_width = int(round(in_width * scale))
    resized_height = int(round(in_height * scale))
    resized = cv2.resize(frame, (resized_width, resized_height), interpolation=cv2.INTER_AREA)
    out = np.full((output_height, output_width, 3), pad_value, dtype=np.uint8)
    pad_left = (output_width - resized_width) // 2
    pad_top = (output_height - resized_height) // 2
    out[pad_top : pad_top + resized_height, pad_left : pad_left + resized_width] = resized
    meta = {
        "input_height": in_height,
        "input_width": in_width,
        "output_height": output_height,
        "output_width": output_width,
        "scale": scale,
        "resized_height": resized_height,
        "resized_width": resized_width,
        "pad_top": pad_top,
        "pad_bottom": output_height - resized_height - pad_top,
        "pad_left": pad_left,
        "pad_right": output_width - resized_width - pad_left,
    }
    return out, meta


def transform_frame(frame: Any, mode: str, output_height: int, output_width: int) -> tuple[Any, dict[str, Any]]:
    """按指定几何模式转换 RGB frame。"""
    if mode == "letterbox":
        return letterbox_frame(frame, output_height, output_width)
    if mode == "stretch":
        in_height, in_width = frame.shape[:2]
        out = cv2.resize(frame, (output_width, output_height), interpolation=cv2.INTER_AREA)
        return out, {
            "input_height": in_height,
            "input_width": in_width,
            "output_height": output_height,
            "output_width": output_width,
            "scale_x": output_width / in_width,
            "scale_y": output_height / in_height,
            "pad_top": 0,
            "pad_bottom": 0,
            "pad_left": 0,
            "pad_right": 0,
        }
    if mode == "keep":
        return frame.copy(), {
            "input_height": frame.shape[0],
            "input_width": frame.shape[1],
            "output_height": frame.shape[0],
            "output_width": frame.shape[1],
            "scale": 1.0,
            "pad_top": 0,
            "pad_bottom": 0,
            "pad_left": 0,
            "pad_right": 0,
        }
    raise ValueError(f"Unknown resize mode: {mode}")


def read_video_rgb(video_path: Path, max_frames: int | None, mode: str, output_height: int, output_width: int) -> tuple[Any, dict[str, Any]]:
    """读取 mp4 并返回 RGB uint8 [T,H,W,3]。"""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Could not open video: {video_path}")
    frames = []
    geometry_meta = None
    while True:
        ok, bgr = cap.read()
        if not ok:
            break
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        transformed, current_meta = transform_frame(rgb, mode, output_height, output_width)
        if geometry_meta is None:
            geometry_meta = current_meta
        frames.append(transformed)
        if max_frames is not None and len(frames) >= max_frames:
            break
    cap.release()
    if not frames:
        raise ValueError(f"No frames decoded from video: {video_path}")
    return np.stack(frames, axis=0).astype(np.uint8), geometry_meta or {}


def base_motion_report(state: Any, action: Any) -> dict[str, Any]:
    """计算固定底盘相关审计量。"""
    base_pos = state[:, 0:3]
    base_rot = canonicalize_quat_sequence_xyzw(state[:, 3:7])
    base_motion = action[:, 0:4] if len(action) else np.zeros((0, 4), dtype=np.float32)
    pos_drift = np.linalg.norm(base_pos - base_pos[0:1], axis=1)
    rel_base_rot = quat_mul_xyzw(base_rot, quat_inv_xyzw(base_rot[0:1]))
    rot_drift = np.linalg.norm(quat_to_axis_angle_xyzw(rel_base_rot), axis=1)
    motion_norm = np.linalg.norm(base_motion, axis=1) if len(base_motion) else np.asarray([0.0])
    return {
        "max_base_position_drift": float(pos_drift.max(initial=0.0)),
        "max_base_rotation_drift_rad": float(rot_drift.max(initial=0.0)),
        "max_base_motion_command_norm": float(motion_norm.max(initial=0.0)),
    }


def validate_modality(root: Path) -> dict[str, Any]:
    """读取并验证 modality.json 中的 PandaOmron state/action 切片。"""
    path = root / "meta" / "modality.json"
    if not path.exists():
        return {"exists": False}
    modality = read_json(path)
    expected_state = {
        "end_effector_position_relative": (7, 10),
        "end_effector_rotation_relative": (10, 14),
        "gripper_qpos": (14, 16),
    }
    expected_action = {
        "end_effector_position": (5, 8),
        "end_effector_rotation": (8, 11),
        "gripper_close": (11, 12),
    }
    issues = []
    for name, (start, end) in expected_state.items():
        item = modality.get("state", {}).get(name)
        if item is None or int(item.get("start", -1)) != start or int(item.get("end", -1)) != end:
            issues.append(f"state.{name} expected {start}:{end}, got {item}")
    for name, (start, end) in expected_action.items():
        item = modality.get("action", {}).get(name)
        if item is None or int(item.get("start", -1)) != start or int(item.get("end", -1)) != end:
            issues.append(f"action.{name} expected {start}:{end}, got {item}")
    return {"exists": True, "issues": issues, "raw": modality}


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """计算文件 SHA256。"""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def h5_write_string(h5: Any, key: str, value: str) -> None:
    """写入 HDF5 string scalar dataset。"""
    dtype = h5py.string_dtype(encoding="utf-8")
    h5.create_dataset(key, data=str(value), dtype=dtype)


def write_hdf5(
    output_path: Path,
    rgb: Any,
    state: Any,
    action: Any,
    embodied_state: Any,
    timestamps: Any,
    strings: dict[str, str],
    metadata: dict[str, Any],
    frame_annotations: dict[str, Any] | None,
    compression: str | None,
) -> None:
    """写入 RPCL Stage A HDF5 sequence。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(output_path, "w") as h5:
        rgb_chunks = (min(8, len(rgb)),) + tuple(rgb.shape[1:])
        h5.create_dataset("rgb", data=rgb, dtype="uint8", compression=compression, chunks=rgb_chunks)
        h5.create_dataset("state", data=state.astype(np.float32), dtype="float32", compression=compression)
        h5.create_dataset("action", data=action.astype(np.float32), dtype="float32", compression=compression)
        h5.create_dataset("embodied_state", data=embodied_state.astype(np.float32), dtype="float32", compression=compression)
        h5.create_dataset("timestamps", data=timestamps.astype(np.float64), dtype="float64", compression=compression)
        for key, values in (frame_annotations or {}).items():
            h5.create_dataset(key, data=values, compression=compression)
        for key, value in strings.items():
            h5_write_string(h5, key, value)
        h5_write_string(h5, "metadata_json", json.dumps(to_jsonable(metadata), ensure_ascii=False, sort_keys=True))
        h5.attrs["schema_version"] = SCHEMA_VERSION


def convert_one_episode(
    root: Path,
    parquet_path: Path,
    video_path: Path,
    output_path: Path,
    episode_index: int,
    tasks: dict[int, str],
    episodes_meta: dict[int, dict[str, Any]],
    args: argparse.Namespace,
    dataset_info: dict[str, Any],
    modality_report: dict[str, Any],
) -> dict[str, Any]:
    """转换单个 LeRobot episode 为一个 RPCL HDF5。"""
    env_id = str(args.env_id or infer_robocasa_env_id(root) or "").strip()
    if not env_id:
        raise ValueError(
            "无法从 LeRobot root 推断 RoboCasa env class。"
            "请通过 --env-id 显式指定，例如 PickPlaceCounterToCabinet。"
        )
    df = pd.read_parquet(parquet_path)
    required = ["observation.state", "action", "timestamp", "frame_index", "task_index"]
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise ValueError(f"{parquet_path} missing required columns: {missing}")

    state = ndarray_from_series(df["observation.state"], "float64")
    action_all = ndarray_from_series(df["action"], "float64")
    timestamps = df["timestamp"].to_numpy(dtype=np.float64)
    task_index = int(df.iloc[0]["task_index"])
    task_name = tasks.get(task_index)
    if task_name is None:
        meta_tasks = episodes_meta.get(episode_index, {}).get("tasks", [])
        task_name = str(meta_tasks[0]) if meta_tasks else f"task_index_{task_index}"

    rgb, geometry = read_video_rgb(
        video_path=video_path,
        max_frames=None,
        mode=args.resize_mode,
        output_height=args.output_height,
        output_width=args.output_width,
    )

    usable_frames = min(len(df), len(rgb))
    if usable_frames < args.min_frames:
        raise ValueError(f"episode {episode_index} has only {usable_frames} usable frames, min_frames={args.min_frames}")
    if usable_frames < len(df) or usable_frames < len(rgb):
        state = state[:usable_frames]
        action_all = action_all[:usable_frames]
        timestamps = timestamps[:usable_frames]
        rgb = rgb[:usable_frames]

    action_transition = action_all[: usable_frames - 1]
    annotation_dtypes = {
        "annotation.human.subtask": np.int64,
        "annotation.human.subtask_name": np.int64,
        "annotation.human.subtask_stage": np.int64,
        "subtask_idx": np.int64,
        "next.reward": np.float32,
        "next.done": np.bool_,
    }
    frame_annotations = {
        key: df[key].to_numpy(dtype=dtype)[:usable_frames]
        for key, dtype in annotation_dtypes.items()
        if key in df.columns
    }
    embodied_state, embodied_schema = build_embodied_state_26d(state, action_all)
    base_report = base_motion_report(state, action_transition)
    reject_reasons = []
    if base_report["max_base_motion_command_norm"] > args.base_motion_threshold:
        reject_reasons.append(
            f"base motion command norm {base_report['max_base_motion_command_norm']:.6g} > {args.base_motion_threshold}"
        )
    if base_report["max_base_position_drift"] > args.base_position_drift_threshold:
        reject_reasons.append(
            f"base position drift {base_report['max_base_position_drift']:.6g} > {args.base_position_drift_threshold}"
        )
    if base_report["max_base_rotation_drift_rad"] > args.base_rotation_drift_threshold:
        reject_reasons.append(
            f"base rotation drift {base_report['max_base_rotation_drift_rad']:.6g} > {args.base_rotation_drift_threshold}"
        )
    if reject_reasons and not args.allow_moving_base:
        raise ValueError("; ".join(reject_reasons))

    if len(rgb) != len(embodied_state) + 1:
        raise AssertionError(f"rgb length {len(rgb)} != embodied_state length {len(embodied_state)} + 1")
    if state.shape != (len(rgb), 16):
        raise AssertionError(f"state shape mismatch: {state.shape}, rgb len={len(rgb)}")
    if action_transition.shape != (len(rgb) - 1, 12):
        raise AssertionError(f"action shape mismatch: {action_transition.shape}, rgb len={len(rgb)}")
    if embodied_state.shape != (len(rgb) - 1, 26):
        raise AssertionError(f"embodied_state shape mismatch: {embodied_state.shape}, rgb len={len(rgb)}")

    metadata = {
        "env_id": env_id,
        "environment_class": env_id,
        "task_name": task_name,
        "subtask_id": task_name,
        "source_dataset_root": str(root),
        "source_parquet_path": str(parquet_path),
        "source_video_path": str(video_path),
        "source_video_sha256": sha256_file(video_path) if args.hash_video else None,
        "dataset_info": dataset_info,
        "modality_validation": modality_report,
        "episode_metadata": episodes_meta.get(episode_index, {}),
        "camera_name": args.camera,
        "geometry": geometry,
        "resize_mode": args.resize_mode,
        "base_audit": base_report,
        "embodied_schema": embodied_schema,
        "state_schema": {
            "observation.state": {
                "base_position": [0, 3],
                "base_rotation_xyzw": [3, 7],
                "eef_position_relative": [7, 10],
                "eef_rotation_relative_xyzw": [10, 14],
                "gripper_qpos": [14, 16],
            },
            "action": {
                "base_motion": [0, 4],
                "control_mode": [4, 5],
                "eef_position": [5, 8],
                "eef_rotation": [8, 11],
                "gripper_close": [11, 12],
            },
        },
        "notes": [
            "Stage A data only: no disturbance_labels, verification_labels, flow, or DINO features are stored.",
            "Available RoboCasa frame-level subtask annotations are preserved for Stage B label construction.",
            "Quaternion convention is assumed xyzw, matching RoboCasa/PandaOmron modality interpretation.",
        ],
        "frame_annotation_keys": sorted(frame_annotations),
    }
    strings = {
        "env_id": env_id,
        "episode_id": f"episode_{episode_index:06d}",
        "subtask_id": task_name,
        "task_name": task_name,
        "source": args.source,
        "camera_name": args.camera,
    }
    if not args.dry_run:
        if output_path.exists() and not args.overwrite:
            raise FileExistsError(f"Output exists, pass --overwrite to replace: {output_path}")
        write_hdf5(
            output_path=output_path,
            rgb=rgb,
            state=state.astype(np.float32),
            action=action_transition.astype(np.float32),
            embodied_state=embodied_state,
            timestamps=timestamps.astype(np.float64),
            strings=strings,
            metadata=metadata,
            frame_annotations=frame_annotations,
            compression=args.compression,
        )

    return {
        "episode_index": episode_index,
        "status": "converted",
        "env_id": env_id,
        "output_path": str(output_path),
        "parquet_path": str(parquet_path),
        "video_path": str(video_path),
        "task_index": task_index,
        "task_name": task_name,
        "frames": int(len(rgb)),
        "transitions": int(len(embodied_state)),
        "rgb_shape": list(rgb.shape),
        "state_shape": list(state.shape),
        "action_shape": list(action_transition.shape),
        "embodied_state_shape": list(embodied_state.shape),
        "frame_annotation_keys": sorted(frame_annotations),
        "geometry": geometry,
        "base_audit": base_report,
    }


def selected_episode_indices(available: list[int], requested: list[int] | None, max_episodes: int | None) -> list[int]:
    """根据 CLI 选择 episode index。"""
    if requested:
        available_set = set(available)
        return [idx for idx in requested if idx in available_set]
    if max_episodes is not None:
        return available[:max_episodes]
    return available


def build_parser() -> argparse.ArgumentParser:
    """构造 CLI parser。"""
    parser = argparse.ArgumentParser(description="Convert RoboCasa365 LeRobot episodes to RPCL Stage A HDF5.")
    parser.add_argument("lerobot_root", type=Path, help="Path to a LeRobot dataset root containing meta/, data/, videos/.")
    parser.add_argument("--output-dir", type=Path, required=True, help="Directory to write RPCL HDF5 sequences.")
    parser.add_argument("--report-json", type=Path, help="Path to write conversion report JSON.")
    parser.add_argument("--camera", default=DEFAULT_CAMERA, help=f"Camera video key, default: {DEFAULT_CAMERA}")
    parser.add_argument(
        "--env-id",
        default=None,
        help="RoboCasa environment class. Inferred from the official root when omitted.",
    )
    parser.add_argument("--source", default="human", help="Source string written to HDF5, default: human.")
    parser.add_argument("--max-episodes", type=int, help="Convert only the first N episodes.")
    parser.add_argument("--episode-index", type=int, action="append", help="Specific episode index to convert; can repeat.")
    parser.add_argument("--min-frames", type=int, default=9, help="Minimum usable RGB frames per episode.")
    parser.add_argument("--output-height", type=int, default=DEFAULT_OUTPUT_HEIGHT)
    parser.add_argument("--output-width", type=int, default=DEFAULT_OUTPUT_WIDTH)
    parser.add_argument("--resize-mode", choices=["letterbox", "stretch", "keep"], default="letterbox")
    parser.add_argument("--compression", choices=["gzip", "lzf", "none"], default="gzip")
    parser.add_argument("--base-motion-threshold", type=float, default=1e-6)
    parser.add_argument("--base-position-drift-threshold", type=float, default=5e-3)
    parser.add_argument("--base-rotation-drift-threshold", type=float, default=5e-3)
    parser.add_argument("--allow-moving-base", action="store_true", help="Do not reject episodes that fail fixed-base audit.")
    parser.add_argument("--dry-run", action="store_true", help="Validate and report without writing HDF5.")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing HDF5 outputs.")
    parser.add_argument("--hash-video", action="store_true", help="Compute SHA256 for source videos; slower but reproducible.")
    return parser


def main() -> int:
    """命令行入口。"""
    parser = build_parser()
    args = parser.parse_args()
    if args.compression == "none":
        args.compression = None
    root = args.lerobot_root.expanduser().resolve()
    if not root.exists():
        print(f"Path does not exist: {root}")
        return 2
    if not (root / "meta").is_dir() or not (root / "data").is_dir() or not (root / "videos").is_dir():
        print(f"Expected LeRobot root with meta/, data/, videos/: {root}")
        return 2

    try:
        load_required_dependencies()
    except RuntimeError as exc:
        print(exc)
        return 2

    info = read_json(root / "meta" / "info.json") if (root / "meta" / "info.json").exists() else {}
    chunks_size = int(info.get("chunks_size", 1000))
    dataset_info = {
        "codebase_version": info.get("codebase_version"),
        "robot_type": info.get("robot_type"),
        "fps": info.get("fps"),
        "total_episodes": info.get("total_episodes"),
        "total_frames": info.get("total_frames"),
        "total_videos": info.get("total_videos"),
    }
    modality_report = validate_modality(root)
    if modality_report.get("issues"):
        print("Modality issues:")
        for issue in modality_report["issues"]:
            print(f"  - {issue}")
        return 1

    parquets = collect_episode_parquets(root)
    available = sorted(parquets)
    selected = selected_episode_indices(available, args.episode_index, args.max_episodes)
    tasks = load_tasks(root)
    episodes_meta = load_episode_metadata(root)

    report: dict[str, Any] = {
        "source_root": str(root),
        "output_dir": str(args.output_dir),
        "env_id": args.env_id or infer_robocasa_env_id(root),
        "camera": args.camera,
        "resize_mode": args.resize_mode,
        "output_height": args.output_height,
        "output_width": args.output_width,
        "dataset_info": dataset_info,
        "selected_episode_indices": selected,
        "converted": [],
        "failed": [],
    }

    for episode_index in selected:
        parquet_path = parquets[episode_index]
        output_path = args.output_dir / f"episode_{episode_index:06d}.hdf5"
        try:
            video_path = find_video_path(root, args.camera, episode_index, chunks_size)
            result = convert_one_episode(
                root=root,
                parquet_path=parquet_path,
                video_path=video_path,
                output_path=output_path,
                episode_index=episode_index,
                tasks=tasks,
                episodes_meta=episodes_meta,
                args=args,
                dataset_info=dataset_info,
                modality_report=modality_report,
            )
            report["converted"].append(result)
            print(
                f"converted episode={episode_index:06d} frames={result['frames']} "
                f"transitions={result['transitions']} -> {output_path}"
            )
        except Exception as exc:
            failure = {
                "episode_index": episode_index,
                "env_id": args.env_id or infer_robocasa_env_id(root),
                "parquet_path": str(parquet_path),
                "error": str(exc),
            }
            report["failed"].append(failure)
            print(f"FAILED episode={episode_index:06d}: {exc}")
            if not args.dry_run:
                continue

    if args.report_json:
        args.report_json.parent.mkdir(parents=True, exist_ok=True)
        with args.report_json.open("w", encoding="utf-8") as f:
            json.dump(to_jsonable(report), f, ensure_ascii=False, indent=2)
        print(f"saved report: {args.report_json}")

    print(f"done: converted={len(report['converted'])}, failed={len(report['failed'])}")
    return 0 if report["converted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
