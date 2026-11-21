"""Build Stage B labels for RPCL RoboCasa HDF5 sequences.

This script adds transition-level Stage B labels to RPCL HDF5 sequences.  It
supports two storage modes:

- copy mode (legacy): copy each source HDF5 into ``--output-dir`` first
- in-place mode (recommended): append labels to the source HDF5 and keep only
  manifests/reports under ``--output-dir``

- disturbance labels: all zeros by default
- verification labels: either the episode tail or every annotated subtask tail
  is set to 1

It also writes a new manifest per split that points to the labeled HDF5 files
and a small JSON report with class-balance statistics.


python /workspace/data_construction/build_stage_b_labels.py \
  --split-dir /data/rpcl/example/splits/task_level \
  --output-dir /data/rpcl/example/stage_b_manifests/subtask_tail4_stride16_positive1 \
  --in-place \
  --verification-tail-transitions 4 \
  --disturbance-mode zero \
  --verification-mode subtask_tail \
  --subtask-key subtask_idx \
  --report-temporal-window 8 \
  --report-stride 16 \
  --report-boundary-key subtask_idx \
  --report-verification-loss-mode last \
  --report-positive-windows-per-segment 1

"""

from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import h5py
import numpy as np


FRAME_KEYS = ("rgb", "frames", "images", "visual_features", "dino_features", "patch_tokens")
DISTURBANCE_KEYS = ("disturbance_labels", "disturbance_label")
VERIFICATION_KEYS = (
    "verification_labels",
    "verification_label",
    "ready_to_verify_labels",
    "ready_to_verify_label",
)


@dataclass(frozen=True)
class LabelSpec:
    """Compact summary stored in HDF5 attrs and manifest metadata."""

    schema_version: str = "stage_b_transition_v1"
    disturbance_mode: str = "zero"
    verification_mode: str = "tail"
    verification_tail_transitions: int = 4
    subtask_key: str = "subtask_idx"


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return {"sequences": payload}
    if not isinstance(payload, dict):
        raise ValueError(f"Unsupported manifest format: {path}")
    if "sequences" not in payload:
        if "entries" in payload:
            payload["sequences"] = payload["entries"]
        else:
            raise ValueError(f"Manifest does not contain sequences/entries: {path}")
    return payload


def _resolve_path(entry: dict[str, Any], manifest_path: Path) -> Path:
    raw = entry.get("hdf5_path") or entry.get("path")
    if raw is None:
        raise ValueError(f"manifest entry missing hdf5_path/path: {entry}")
    path = Path(raw)
    if not path.is_absolute():
        path = (manifest_path.parent / path).resolve()
    return path


def _first_dataset(data: h5py.File, keys: tuple[str, ...]) -> h5py.Dataset | None:
    for key in keys:
        if key in data:
            return data[key]
    return None


def _num_frames(path: Path) -> int:
    with h5py.File(path, "r") as data:
        dataset = _first_dataset(data, FRAME_KEYS)
        if dataset is None:
            raise ValueError(f"{path} does not contain a known frame/feature dataset")
        return int(dataset.shape[0])


def _subtask_runs(values: np.ndarray) -> list[tuple[int, int]]:
    """Return valid contiguous frame runs as inclusive ``(start, end)`` pairs."""
    values = np.asarray(values).reshape(-1)
    if values.size == 0:
        return []
    runs: list[tuple[int, int]] = []
    start = 0
    for index in range(1, values.shape[0] + 1):
        if index == values.shape[0] or values[index] != values[start]:
            try:
                valid = int(values[start]) >= 0
            except (TypeError, ValueError):
                valid = bool(str(values[start]).strip())
            if valid:
                runs.append((start, index - 1))
            start = index
    return runs


def _make_labels(
    num_frames: int,
    spec: LabelSpec,
    subtask_values: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, int]:
    num_transitions = max(num_frames - 1, 0)
    disturbance = np.zeros(num_transitions, dtype=np.float32)
    verification = np.zeros(num_transitions, dtype=np.float32)
    if spec.verification_mode == "tail":
        if num_transitions > 0:
            tail = max(0, min(int(spec.verification_tail_transitions), num_transitions))
            if tail > 0:
                verification[-tail:] = 1.0
        num_subtask_segments = int(num_transitions > 0)
    elif spec.verification_mode == "subtask_tail":
        if subtask_values is None:
            raise ValueError(
                f"verification_mode=subtask_tail requires HDF5 dataset {spec.subtask_key!r}"
            )
        if int(subtask_values.shape[0]) != num_frames:
            raise ValueError(
                f"{spec.subtask_key} length {subtask_values.shape[0]} != num_frames {num_frames}"
            )
        runs = _subtask_runs(subtask_values)
        tail = max(0, int(spec.verification_tail_transitions))
        for frame_start, frame_end in runs:
            # Labels are consumed with target alignment: transition t predicts
            # frame t+1.  Therefore the last N frames of [start, end] map to
            # transition indices [frame_start_of_tail - 1, end - 1].
            target_start = max(frame_start, frame_end - tail + 1)
            transition_start = max(0, target_start - 1)
            transition_end = min(frame_end, num_transitions)
            if transition_end > transition_start:
                verification[transition_start:transition_end] = 1.0
        num_subtask_segments = len(runs)
    elif spec.verification_mode == "zero":
        num_subtask_segments = 0
    else:
        raise ValueError(f"Unsupported verification_mode: {spec.verification_mode}")
    if spec.disturbance_mode != "zero":
        raise ValueError(f"Unsupported disturbance_mode: {spec.disturbance_mode}")
    return disturbance, verification, num_subtask_segments


def _sampled_verification_stats(
    verification: np.ndarray,
    num_frames: int,
    temporal_window: int,
    stride: int,
    boundaries: np.ndarray | None = None,
    loss_mode: str = "all",
    positive_windows_per_segment: int = 0,
) -> dict[str, Any]:
    if temporal_window <= 0 or stride <= 0:
        raise ValueError("temporal_window and stride must be positive")
    positive = 0
    total = 0
    windows = 0
    if loss_mode not in {"all", "last"}:
        raise ValueError("loss_mode must be all or last")
    if positive_windows_per_segment < 0:
        raise ValueError("positive_windows_per_segment must be non-negative")

    segments: list[tuple[int, int]] = []
    if boundaries is None:
        segments.append((0, num_frames))
    else:
        boundaries = np.asarray(boundaries).reshape(-1)
        if boundaries.shape[0] != num_frames:
            raise ValueError("boundary length does not match num_frames")
        run_start = 0
        for frame_index in range(1, num_frames + 1):
            if frame_index == num_frames or boundaries[frame_index] != boundaries[run_start]:
                try:
                    valid_run = int(boundaries[run_start]) >= 0
                except (TypeError, ValueError):
                    valid_run = bool(str(boundaries[run_start]).strip())
                if valid_run:
                    segments.append((run_start, frame_index))
                run_start = frame_index

    starts: list[int] = []
    forced_positive_windows = 0
    for segment_start, segment_end in segments:
        segment_starts = set(
            range(segment_start, segment_end - temporal_window, stride)
        )
        if positive_windows_per_segment:
            first_last_label = segment_start + temporal_window - 1
            last_label_exclusive = segment_end - 1
            positive_indices = np.flatnonzero(
                verification[first_last_label:last_label_exclusive] > 0.5
            )
            if positive_indices.size:
                positive_indices = positive_indices + first_last_label
                for label_index in positive_indices[-positive_windows_per_segment:]:
                    start = int(label_index) - temporal_window + 1
                    if start not in segment_starts:
                        forced_positive_windows += 1
                    segment_starts.add(start)
        starts.extend(sorted(segment_starts))
    for start in starts:
        labels = verification[start : start + temporal_window]
        if loss_mode == "last":
            labels = labels[-1:]
        positive += int(labels.sum())
        total += int(labels.size)
        windows += 1
    return {
        "sampled_windows": windows,
        "sampled_verification_positive": positive,
        "sampled_verification_total": total,
        "forced_positive_windows_added": forced_positive_windows,
    }


def _replace_dataset(group: h5py.File, name: str, values: np.ndarray) -> None:
    if name in group:
        del group[name]
    group.create_dataset(name, data=values, dtype=values.dtype)


def _label_stats_from_file(
    path: Path,
    temporal_window: int,
    stride: int,
    boundary_key: str | None,
    loss_mode: str,
    positive_windows_per_segment: int,
) -> dict[str, Any]:
    with h5py.File(path, "r") as data:
        disturbance = np.asarray(data["disturbance_labels"], dtype=np.float32).reshape(-1)
        verification = np.asarray(data["verification_labels"], dtype=np.float32).reshape(-1)
        boundaries = (
            np.asarray(data[boundary_key]).reshape(-1)
            if boundary_key and boundary_key in data
            else None
        )
    num_transitions = int(verification.shape[0])
    return {
        "num_frames": int(num_transitions + 1),
        "num_transitions": num_transitions,
        "disturbance_positive": int(disturbance.sum()),
        "verification_positive": int(verification.sum()),
        "verification_positive_fraction": float(verification.mean() if verification.size else 0.0),
        "suggested_verification_pos_weight": (
            float((num_transitions - verification.sum()) / max(verification.sum(), 1.0))
            if num_transitions > 0
            else 0.0
        ),
        **_sampled_verification_stats(
            verification,
            num_transitions + 1,
            temporal_window,
            stride,
            boundaries,
            loss_mode,
            positive_windows_per_segment,
        ),
    }


def _write_label_file(
    source_path: Path,
    dest_path: Path,
    spec: LabelSpec,
    overwrite: bool,
    temporal_window: int,
    stride: int,
    report_boundary_key: str | None,
    report_loss_mode: str,
    report_positive_windows_per_segment: int,
    in_place: bool,
) -> dict[str, Any]:
    # This is the Completion/nominal label builder. Never overwrite or silently
    # reuse an injected Full's legacy event labels as approved Stage-B targets.
    # Check before copying, unlinking a destination, or opening in write mode.
    with h5py.File(source_path, "r") as source:
        if "metadata_json" in source:
            raw = source["metadata_json"][()]
            metadata = json.loads(raw.decode() if isinstance(raw, bytes) else raw)
            event = metadata.get("event") or {}
            if (event.get("intervention_frame") is not None
                    or metadata.get("generation_protocol_v2", {}).get("injection_transition") is not None):
                raise ValueError("DISTURBANCE_FULL_REQUIRES_SEPARATE_APPROVED_LABEL_PROTOCOL")
    if in_place:
        if source_path.resolve() != dest_path.resolve():
            raise ValueError("in-place label generation requires source_path == dest_path")
        if not source_path.exists():
            raise FileNotFoundError(source_path)
        if not overwrite:
            with h5py.File(source_path, "r") as data:
                if "disturbance_labels" in data and "verification_labels" in data:
                    return _label_stats_from_file(
                        source_path,
                        temporal_window,
                        stride,
                        report_boundary_key,
                        report_loss_mode,
                        report_positive_windows_per_segment,
                    )
    else:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        if dest_path.exists():
            if not overwrite:
                with h5py.File(dest_path, "r") as data:
                    if "disturbance_labels" in data and "verification_labels" in data:
                        return _label_stats_from_file(
                            dest_path,
                            temporal_window,
                            stride,
                            report_boundary_key,
                            report_loss_mode,
                            report_positive_windows_per_segment,
                        )
                    raise FileExistsError(
                        f"Output file already exists without labels: {dest_path}"
                    )
            dest_path.unlink()
        shutil.copy2(source_path, dest_path)

    num_frames = _num_frames(dest_path)
    with h5py.File(dest_path, "r") as data:
        subtask_values = (
            np.asarray(data[spec.subtask_key]) if spec.subtask_key in data else None
        )
    disturbance, verification, num_subtask_segments = _make_labels(
        num_frames, spec, subtask_values
    )
    with h5py.File(dest_path, "a") as data:
        _replace_dataset(data, "disturbance_labels", disturbance)
        _replace_dataset(data, "disturbance_label", disturbance)
        _replace_dataset(data, "verification_labels", verification)
        _replace_dataset(data, "verification_label", verification)
        _replace_dataset(data, "ready_to_verify_labels", verification)
        _replace_dataset(data, "ready_to_verify_label", verification)
        data.attrs["stage_b_label_spec_json"] = json.dumps(asdict(spec), ensure_ascii=False)
        data.attrs["source_hdf5_path"] = str(source_path)
    num_transitions = int(disturbance.shape[0])
    return {
        "num_frames": int(num_frames),
        "num_transitions": num_transitions,
        "disturbance_positive": int(disturbance.sum()),
        "verification_positive": int(verification.sum()),
        "verification_positive_fraction": float(verification.mean() if verification.size else 0.0),
        "num_subtask_segments": num_subtask_segments,
        "suggested_verification_pos_weight": (
            float((num_transitions - verification.sum()) / max(verification.sum(), 1.0))
            if num_transitions > 0
            else 0.0
        ),
        **_sampled_verification_stats(
            verification,
            num_frames,
            temporal_window,
            stride,
            subtask_values if report_boundary_key else None,
            report_loss_mode,
            report_positive_windows_per_segment,
        ),
    }


def _build_split(
    source_manifest_path: Path,
    output_root: Path,
    spec: LabelSpec,
    overwrite: bool,
    temporal_window: int,
    stride: int,
    report_boundary_key: str | None,
    report_loss_mode: str,
    report_positive_windows_per_segment: int,
    in_place: bool,
) -> dict[str, Any]:
    output_root.mkdir(parents=True, exist_ok=True)
    payload = _load_json(source_manifest_path)
    split_name = str(payload.get("split") or source_manifest_path.stem)
    source_sequences = payload["sequences"]
    output_sequences: list[dict[str, Any]] = []
    report_sequences: list[dict[str, Any]] = []

    for entry in source_sequences:
        source_path = _resolve_path(entry, source_manifest_path)
        if in_place:
            dest_path = source_path.resolve()
        else:
            relative_dir = source_path.parent.name
            dest_path = (output_root / split_name / relative_dir / source_path.name).resolve()
        stats = _write_label_file(
            source_path,
            dest_path,
            spec,
            overwrite=overwrite,
            temporal_window=temporal_window,
            stride=stride,
            report_boundary_key=report_boundary_key,
            report_loss_mode=report_loss_mode,
            report_positive_windows_per_segment=report_positive_windows_per_segment,
            in_place=in_place,
        )

        new_entry = dict(entry)
        new_entry["hdf5_path"] = str(dest_path)
        new_entry["source_hdf5_path"] = str(source_path)
        output_sequences.append(new_entry)

        report_sequences.append(
            {
                "episode_id": entry.get("episode_id") or entry.get("id"),
                "subtask_id": entry.get("subtask_id"),
                "source_hdf5_path": str(source_path),
                "label_hdf5_path": str(dest_path),
                **stats,
            }
        )

    output_manifest = dict(payload)
    output_manifest.pop("entries", None)
    output_manifest["schema_version"] = payload.get("schema_version", "1")
    output_manifest["split"] = split_name
    output_manifest["label_schema"] = asdict(spec)
    output_manifest["source_manifest"] = str(source_manifest_path)
    output_manifest["sequences"] = output_sequences
    output_manifest["entries"] = output_sequences
    output_manifest["num_sequences"] = len(output_sequences)
    manifest_name = f"rpcl_v1_stage_b_{split_name}.json"
    (output_root / manifest_name).write_text(
        json.dumps(output_manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    sampled_positive = sum(row["sampled_verification_positive"] for row in report_sequences)
    sampled_total = sum(row["sampled_verification_total"] for row in report_sequences)
    return {
        "split": split_name,
        "manifest": str(output_root / manifest_name),
        "num_sequences": len(output_sequences),
        "sequence_stats": report_sequences,
        "sampled_label_stats": {
            "temporal_window": temporal_window,
            "stride": stride,
            "windows": sum(row["sampled_windows"] for row in report_sequences),
            "verification_positive": sampled_positive,
            "verification_total": sampled_total,
            "positive_windows_per_segment": report_positive_windows_per_segment,
            "forced_positive_windows_added": sum(
                row["forced_positive_windows_added"] for row in report_sequences
            ),
            "verification_positive_fraction": (
                float(sampled_positive / sampled_total) if sampled_total else 0.0
            ),
            "suggested_verification_pos_weight": (
                float((sampled_total - sampled_positive) / sampled_positive)
                if sampled_positive
                else None
            ),
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Stage B labels for RPCL RoboCasa HDF5 files")
    parser.add_argument(
        "--split-dir",
        default="/data/rpcl/rpcl_stage_a_pickplace_task622_20260831",
        help="Directory containing the Stage A split manifests.",
    )
    parser.add_argument(
        "--output-dir",
        default="/data/rpcl/rpcl_stage_b_pickplace_task622_20260831",
        help=(
            "Output directory for Stage B manifests/reports; in legacy copy mode it also "
            "contains copied labeled HDF5 files."
        ),
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        help=(
            "Append labels directly to source HDF5 files referenced by the split manifests. "
            "This avoids duplicating RGB data; --output-dir stores only manifests/reports."
        ),
    )
    parser.add_argument(
        "--manifest-names",
        nargs="+",
        default=["train_manifest.json", "val_manifest.json", "test_manifest.json"],
        help="Manifests to convert relative to --split-dir.",
    )
    parser.add_argument(
        "--verification-tail-transitions",
        type=int,
        default=4,
        help="Number of terminal transitions per episode/subtask to mark as verification=1.",
    )
    parser.add_argument(
        "--disturbance-mode",
        choices=("zero",),
        default="zero",
        help="Disturbance label policy. Current script supports only zero labels.",
    )
    parser.add_argument(
        "--verification-mode",
        choices=("tail", "subtask_tail", "zero"),
        default="tail",
        help="'tail' marks the episode tail; 'subtask_tail' marks every annotated subtask tail.",
    )
    parser.add_argument(
        "--subtask-key",
        default="subtask_idx",
        help="Frame-level HDF5 dataset used to find contiguous subtask boundaries.",
    )
    parser.add_argument("--report-temporal-window", type=int, default=8)
    parser.add_argument("--report-stride", type=int, default=4)
    parser.add_argument(
        "--report-boundary-key",
        default=None,
        help="Optional frame-level boundary key used to count actual segmented windows.",
    )
    parser.add_argument(
        "--report-verification-loss-mode",
        choices=("all", "last"),
        default="last",
        help="Count positives as the training loss does; recommended: last.",
    )
    parser.add_argument(
        "--report-positive-windows-per-segment",
        type=int,
        default=0,
        help=(
            "Match data.verification_positive_windows_per_segment when reporting sampled "
            "class balance. Zero disables positive-window injection."
        ),
    )
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing output files.")
    parser.add_argument("--dry-run", action="store_true", help="Print actions without writing files.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    split_dir = Path(args.split_dir)
    output_dir = Path(args.output_dir)
    spec = LabelSpec(
        disturbance_mode=args.disturbance_mode,
        verification_mode=args.verification_mode,
        verification_tail_transitions=args.verification_tail_transitions,
        subtask_key=args.subtask_key,
    )

    summary: list[dict[str, Any]] = []
    for manifest_name in args.manifest_names:
        source_manifest_path = split_dir / manifest_name
        if not source_manifest_path.exists():
            continue
        if args.dry_run:
            payload = _load_json(source_manifest_path)
            summary.append(
                {
                    "split": payload.get("split") or source_manifest_path.stem,
                    "manifest": str(source_manifest_path),
                    "num_sequences": len(payload["sequences"]),
                    "dry_run": True,
                }
            )
            continue
        summary.append(
            _build_split(
                source_manifest_path,
                output_dir,
                spec,
                overwrite=args.overwrite,
                temporal_window=args.report_temporal_window,
                stride=args.report_stride,
                report_boundary_key=args.report_boundary_key,
                report_loss_mode=args.report_verification_loss_mode,
                report_positive_windows_per_segment=args.report_positive_windows_per_segment,
                in_place=args.in_place,
            )
        )

    if not summary:
        raise FileNotFoundError(f"No manifest found under {split_dir}")

    overall = {
        "label_spec": asdict(spec),
        "storage_mode": "in_place" if args.in_place else "copy",
        "splits": summary,
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "stage_b_label_report.json").write_text(
        json.dumps(overall, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(json.dumps(overall, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
