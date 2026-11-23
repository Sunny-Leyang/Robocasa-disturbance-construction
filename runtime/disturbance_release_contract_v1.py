"""CPU-only, additive Disturbance inspection and fail-closed release metadata.

This module does not generate scientific labels, simulate, hash a full trajectory,
alter an HDF5, or register a sample. Legacy positive arrays remain historical
artifacts. Boundary-contained indices below are diagnostics, never approved labels.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
from pathlib import Path
from typing import Any

VERSION = "disturbance-release-contract/2"
MANIPULATION_STAGES = {"pick", "place"}


def _text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)


def _plain(value: Any) -> Any:
    if hasattr(value, "tolist"):
        return value.tolist()
    return value


def _event(metadata: dict[str, Any]) -> int | None:
    value = metadata.get("event", {}).get("intervention_frame")
    if value is None:
        value = metadata.get("generation_protocol_v2", {}).get("injection_transition")
    if value is None:
        value = metadata.get("generation_protocol_v2", {}).get("plan", {}).get("event_transition")
    return None if value is None else int(value)


def _positive_runs(indices: list[int]) -> list[list[int]]:
    """Half-open transition ranges; preserves gaps rather than inventing a span."""
    if not indices:
        return []
    result, start, previous = [], indices[0], indices[0]
    for index in indices[1:]:
        if index != previous + 1:
            result.append([start, previous + 1])
            start = index
        previous = index
    return result + [[start, previous + 1]]


def normalize_segments(segments: list[dict[str, Any]], frames: int) -> list[dict[str, Any]]:
    """Do not infer skill names or stage meanings from numeric annotations."""
    result = []
    for item in segments:
        start, end = int(item["start"]), int(item["end_exclusive"])
        if not 0 <= start < end <= frames:
            raise ValueError("INVALID_OFFICIAL_SUBTASK_BOUNDARY")
        result.append({"start": start, "end_exclusive": end,
                       "idx": item.get("idx"), "name": item.get("name"),
                       "stage": _text(item.get("stage", "UNKNOWN")).lower()})
    result.sort(key=lambda x: x["start"])
    if any(a["end_exclusive"] > b["start"] for a, b in zip(result, result[1:])):
        raise ValueError("OVERLAPPING_OFFICIAL_SUBTASKS")
    return result


def inspect_boundaries(frames: int, event: int, segments: list[dict[str, Any]],
                       positive_transition_indices: list[int],
                       event_window: list[int] | None = None,
                       intervention_span: list[int] | None = None,
                       model_transitions: int = 8) -> dict[str, Any]:
    """Four separate interval questions using frame/transition endpoint semantics.

    Frames [a,b) imply transitions [a,b-1). A transition j uses frame j AND j+1.
    The default 17-frame window is the existing E-8..E+8 evidence convention.
    No window clipping, event shifting, label approval or onset inference occurs.
    """
    frames, event = int(frames), int(event)
    if frames < 2 or not 0 <= event < frames - 1:
        raise ValueError("EVENT_NOT_A_VALID_TRANSITION")
    segments = normalize_segments(segments, frames)
    positive = sorted(set(int(i) for i in positive_transition_indices))
    if any(i < 0 or i >= frames - 1 for i in positive):
        raise ValueError("POSITIVE_INDEX_OUTSIDE_TRANSITION_ARRAY")
    at_event = next((s for s in segments if s["start"] <= event < s["end_exclusive"]), None)
    window = list(event_window) if event_window is not None else [event - 8, event + 9]
    a, b = map(int, window)
    window_inside_episode = 0 <= a < b <= frames
    contains_event = a <= event < b - 1
    same_event_subtask = bool(at_event and at_event["start"] <= a and b <= at_event["end_exclusive"])
    legal_stage = bool(at_event and at_event["stage"] in MANIPULATION_STAGES)
    inside_positive = [i for i in positive if at_event and at_event["start"] <= i
                       and i + 1 < at_event["end_exclusive"]]
    outside_positive = sorted(set(positive) - set(inside_positive))
    frame_only_inside = [i for i in positive if at_event and at_event["start"] <= i
                         < at_event["end_exclusive"]]
    window_results = []
    for start in range(max(0, a), max(0, min(b, frames) - model_transitions)):
        # K transitions require K+1 frames. This is not Completion tail-4.
        end_frame_exclusive = start + model_transitions + 1
        if end_frame_exclusive > min(b, frames):
            continue
        window_results.append({"frame_start": start,
                               "frame_end_exclusive": end_frame_exclusive,
                               "transition_start": start,
                               "transition_end_exclusive": start + model_transitions,
                               "single_subtask": bool(at_event and at_event["start"] <= start
                                                      and end_frame_exclusive <= at_event["end_exclusive"])})
    if intervention_span is None:
        intervention = {"status": "UNKNOWN_NOT_INFERRED_FROM_LABEL_DURATION", "frame_range": None}
    else:
        ia, ib = map(int, intervention_span)
        if not 0 <= ia < ib <= frames:
            raise ValueError("INVALID_ACTUAL_INTERVENTION_SPAN")
        intervention = {"status": "RECORDED_SPAN", "frame_range": [ia, ib],
                        "single_subtask": bool(at_event and at_event["start"] <= ia
                                               and ib <= at_event["end_exclusive"])}
    return {
        "frame_count": frames, "transition_count": frames - 1, "event_transition": event,
        "event_subtask": at_event,
        "intervention": intervention,
        "engineering_window": {"frame_range": [a, b], "frames": b - a,
                               "inside_episode": window_inside_episode,
                               "contains_event_transition": contains_event,
                               "single_subtask": same_event_subtask,
                               "legal_pick_or_place": legal_stage,
                               "pass": bool(b - a == 17 and window_inside_episode and contains_event
                                            and same_event_subtask and legal_stage)},
        "legacy_positive_mask": {
            "positive_count": len(positive), "transition_ranges": _positive_runs(positive),
            "indices_outside_event_subtask_by_transition_endpoints": outside_positive,
            "indices_outside_event_subtask_by_start_frame_only": sorted(set(positive) - set(frame_only_inside)),
            "crosses_subtask_by_transition_endpoints": bool(outside_positive),
            "diagnostic_boundary_contained_indices": inside_positive,
            "quarantined_indices": outside_positive,
            "diagnostic_is_approved_label": False,
            "training_status": "PENDING_SCIENTIFIC_LABEL_PROTOCOL",
            "boundary_convention": "transition j requires frames j and j+1 within the same subtask",
        },
        "model_input": {"transitions": model_transitions, "frames": model_transitions + 1,
                        "sampling": "DIAGNOSTIC_ALL_POSSIBLE_WINDOWS_NOT_ACTUAL_LOADER_SELECTION",
                        "actual_loader_selection": "NOT_EVALUATED_BY_THIS_FUNCTION",
                        "windows_in_engineering_clip": window_results,
                        "crossing_count": sum(not w["single_subtask"] for w in window_results)},
        "completion_tail4_applied_to_disturbance": False,
    }


def _segments_from_arrays(ids: list[Any], stages: list[Any]) -> list[dict[str, Any]]:
    if len(ids) != len(stages):
        raise ValueError("SUBTASK_ARRAY_LENGTH_MISMATCH")
    result, start = [], 0
    for end in range(1, len(ids) + 1):
        if end == len(ids) or (ids[end], _text(stages[end])) != (ids[start], _text(stages[start])):
            result.append({"start": start, "end_exclusive": end,
                           "idx": _plain(ids[start]), "stage": _text(stages[start])})
            start = end
    return result


def validate_media_mapping(media: dict[str, Any]) -> dict[str, Any]:
    """Validate an explicit camera/shape/processing/clock chain without decoding.

    This verifies internal consistency of supplied evidence, not that files or
    photons match. Actual Source and renderer evidence must have independent pins.
    A direct 368x640 render is never renamed a resized official 256x256 image.
    """
    errors, pending = [], []
    source = media.get("official_source", {})
    render = media.get("disturbed_render", {})
    processing = media.get("processing", {})
    mapping = media.get("clock_mapping", {})
    for name, value in (("official_source", source), ("disturbed_render", render)):
        if not value.get("camera"):
            pending.append(name.upper() + "_CAMERA")
        if not value.get("evidence_sha256"):
            pending.append(name.upper() + "_EVIDENCE_SHA")
    if source.get("shape_hwc") and source["shape_hwc"] != [256, 256, 3]:
        errors.append("OFFICIAL_SOURCE_NOT_SQUARE_256")
    if not source.get("shape_hwc"):
        pending.append("OFFICIAL_SOURCE_SHAPE")
    if source.get("camera") and render.get("camera") and source["camera"] != render["camera"]:
        errors.append("NOMINAL_DISTURBED_CAMERA_ID_MISMATCH")
    if not render.get("model_camera_binding_sha256"):
        pending.append("MODEL_CAMERA_BINDING")
    if render.get("representation") == "direct_simulator_render" and processing.get("source_kind") == "official_source_mp4":
        errors.append("DIRECT_RENDER_MISREPRESENTED_AS_OFFICIAL_MEDIA_PREPROCESS")
    input_hw, output_hw = processing.get("input_hw"), processing.get("output_hw")
    operation = processing.get("operation")
    if operation == "letterbox" and input_hw and output_hw:
        resize = processing.get("resize_hw")
        padding = processing.get("padding_top_bottom_left_right")
        if not resize or not padding or len(padding) != 4:
            pending.append("LETTERBOX_PARAMETERS")
        else:
            if resize[0] + padding[0] + padding[1] != output_hw[0] or resize[1] + padding[2] + padding[3] != output_hw[1]:
                errors.append("LETTERBOX_OUTPUT_GEOMETRY_MISMATCH")
            if input_hw[0] * resize[1] != input_hw[1] * resize[0]:
                errors.append("NONUNIFORM_RESIZE_STRETCH")
    elif operation == "identity" and input_hw and output_hw:
        if input_hw != output_hw:
            errors.append("IDENTITY_GEOMETRY_MISMATCH")
    elif operation not in {"letterbox", "identity"}:
        pending.append("PROCESSING_OPERATION")
    if not mapping.get("evidence_sha256") or not mapping.get("mapping_path"):
        pending.append("CLOCK_MAPPING_EVIDENCE")
    if mapping.get("basis") in {None, "equal_frame_count_only"}:
        pending.append("CLOCK_MAPPING_NOT_ESTABLISHED_BY_FRAME_COUNTS")
    if not mapping.get("native_time_to_media_pts_verified"):
        pending.append("NATIVE_TIME_TO_MEDIA_PTS")
    return {"internally_consistent": not errors, "evidence_complete": not errors and not pending,
            "errors": errors, "pending": pending,
            "image_content_or_projection_equivalence_claimed": False}


def inspect_hdf5(path: str | Path, source_subtasks: list[dict[str, Any]] | None = None,
                 nominal_source: dict[str, Any] | None = None) -> dict[str, Any]:
    """Read shapes and small arrays only; do not decode RGB, simulate or hash Full.

    nominal_source is optional and can hold already verified `timestamps`, `actions`,
    and explicit `media_provenance`. Missing external evidence stays UNKNOWN.
    """
    import h5py
    import numpy as np

    path = Path(path)
    with h5py.File(path, "r") as h5:
        shapes = {key: list(h5[key].shape) for key in h5 if isinstance(h5[key], h5py.Dataset)}
        metadata = json.loads(_text(h5["metadata_json"][()])) if "metadata_json" in h5 else {}
        frames = int(h5["rgb"].shape[0]) if "rgb" in h5 else int(h5["state"].shape[0])
        event = _event(metadata)
        timestamps = h5["timestamps"][:].tolist() if "timestamps" in h5 else []
        ids = h5["subtask_idx"][:].tolist() if "subtask_idx" in h5 else []
        stage_key = "annotation.human.subtask_stage"
        stages = h5[stage_key][:].tolist() if stage_key in h5 else []
        segments = source_subtasks
        if segments is None and len(ids) == frames and len(stages) == frames:
            segments = _segments_from_arrays(ids, stages)
        labels_key = "disturbance_labels" if "disturbance_labels" in h5 else "disturbance_label"
        labels = h5[labels_key][:] if labels_key in h5 else None
        aliases_equal = (bool(np.array_equal(h5["disturbance_labels"][:], h5["disturbance_label"][:]))
                         if "disturbance_labels" in h5 and "disturbance_label" in h5 else None)
        positive = [] if labels is None else np.flatnonzero(np.asarray(labels) > 0).tolist()
        errors = []
        for key, expected in (("state", frames), ("timestamps", frames), ("action", frames - 1),
                              ("embodied_state", frames - 1), ("subtask_idx", frames),
                              (stage_key, frames), (labels_key, frames - 1)):
            if key not in h5:
                errors.append("MISSING_" + key)
            elif len(h5[key]) != expected:
                errors.append("LENGTH_MISMATCH_" + key)
        if aliases_equal is False:
            errors.append("LEGACY_LABEL_ALIAS_MISMATCH")
        if len(timestamps) != frames or not all(math.isfinite(float(t)) for t in timestamps):
            errors.append("TIMESTAMPS_MISSING_OR_NONFINITE")
        elif not all(b > a for a, b in zip(timestamps, timestamps[1:])):
            errors.append("TIMESTAMPS_NOT_STRICTLY_INCREASING")
        nominal = nominal_source or {}
        source_alignment = {"actions": "UNKNOWN", "timestamps": "UNKNOWN"}
        if "actions" in nominal:
            actual = h5["action"][:]
            expected = np.asarray(nominal["actions"])
            source_alignment["actions"] = "PASS_EXACT" if np.array_equal(actual, expected.astype(actual.dtype)) else "FAIL"
            if source_alignment["actions"] == "FAIL": errors.append("SOURCE_ACTION_ALIGNMENT")
        if "timestamps" in nominal:
            source_alignment["timestamps"] = "PASS_EXACT" if np.array_equal(np.asarray(timestamps), np.asarray(nominal["timestamps"])) else "FAIL"
            if source_alignment["timestamps"] == "FAIL": errors.append("SOURCE_TIMESTAMP_ALIGNMENT")
        reward = {"actual_terminal_success": "UNKNOWN", "source_terminal_reward": None,
                  "source_terminal_done": None, "stored_terminal_reward": None,
                  "stored_terminal_done": None,
                  "source_and_disturbed_result_equivalence": "NOT_ASSUMED"}
        for name, out in (("source_next.reward", "source_terminal_reward"),
                          ("source_next.done", "source_terminal_done"),
                          ("next.reward", "stored_terminal_reward"), ("next.done", "stored_terminal_done")):
            if name in h5 and len(h5[name]): reward[out] = _plain(h5[name][-1])
        reward["runtime_result_provenance"] = metadata.get("runtime_result_semantics",
            metadata.get("task_outcome_provenance", "UNKNOWN_LEGACY_MAY_CONTAIN_SOURCE_COPIES"))
        reward["runtime_result_valid"] = (h5["runtime_result_valid"][:].astype(bool).tolist()
                                          if "runtime_result_valid" in h5 else "UNKNOWN_LEGACY")
        clock = {"status": "UNKNOWN_LEGACY_NATIVE_CLOCK_NOT_EMBEDDED"}
        if "source_native_time" in h5 and "runtime_sim_time" in h5:
            native, actual = h5["source_native_time"][:], h5["runtime_sim_time"][:]
            # The original native replay already enforces its 1e-9-second gate.
            matched = (len(native) == frames == len(actual)
                       and bool(np.isfinite(native).all()) and bool(np.isfinite(actual).all())
                       and bool(np.allclose(native, actual, rtol=0, atol=1e-9)))
            clock = {"status": "PASS_RECORDED_NATIVE_CLOCK" if matched else "FAIL_RECORDED_NATIVE_CLOCK",
                     "native_to_media_timestamps_assumed_equal": False,
                     "source_native_first": float(native[0]) if len(native) else None,
                     "runtime_sim_first": float(actual[0]) if len(actual) else None,
                     "media_timestamp_first": timestamps[0] if timestamps else None}
            if not matched: errors.append("NATIVE_RUNTIME_CLOCK_BINDING")
        if "source_frame_index" in h5:
            if not np.array_equal(h5["source_frame_index"][:], np.arange(frames)):
                errors.append("SOURCE_FRAME_INDEX_BINDING")
        native_media = {"status":"UNKNOWN_LEGACY_NATIVE256_NOT_RECORDED"}
        if 'native256_media_contract' in h5.attrs:
            try:
                from rpcl_native256_media_v1 import validate_hdf5_native_media
                # This independent contract path validates actual native/canonical
                # pixels as well as the small arrays; old Full inspection stays read-only.
                native_media = validate_hdf5_native_media(h5,verify_pixels=True)
            except (ValueError,KeyError,TypeError) as error:
                native_media = {"status":"FAIL_NATIVE256_MEDIA_CONTRACT","reason":str(error)}
                errors.append("NATIVE256_MEDIA_CONTRACT")
        boundary = None
        if event is not None and segments is not None:
            boundary = inspect_boundaries(frames, event, segments, positive)
        return {"schema": VERSION, "path": str(path), "frames": frames,
                "event": event, "shapes": shapes, "metadata": metadata,
                "small_array_integrity": {"pass": not errors, "errors": errors},
                "source_alignment": source_alignment, "boundaries": boundary,
                "legacy_label_dataset": labels_key if labels is not None else None,
                "media_provenance": nominal.get("media_provenance", {"status": "UNKNOWN"}),
                "clock_binding": clock,
                "native_media": native_media,
                "task_outcome": reward,
                "read_scope": ("native256 profile: metadata/small arrays and all native/canonical/QA RGB frames; Full SHA not recomputed"
                               if 'native256_media_contract' in h5.attrs else
                               "metadata,shape,small_arrays_only; RGB not read; Full SHA not recomputed")}


def build_sidecar(inspection: dict[str, Any], execution_identity: dict[str, Any],
                  approved_supervision: dict[str, Any] | None = None) -> dict[str, Any]:
    """Preserve engineering evidence separately; default scientific state is pending."""
    evidence = copy.deepcopy(execution_identity)
    metadata = inspection.get("metadata", {})
    event = inspection.get("event")
    result = {
        "schema": VERSION,
        "artifact_kind": "ADDITIVE_METADATA_ONLY_NOT_PHYSICAL_RERUN",
        "identity": evidence,
        "engineering": {"full_completion": evidence.get("full_completion", "UNKNOWN"),
                        "independent_readback": evidence.get("independent_readback", "UNKNOWN"),
                        "content_dedup": evidence.get("content_dedup", "UNKNOWN"),
                        "small_array_integrity": inspection["small_array_integrity"]},
        "event_evidence": {"intervention": {"transition": event, "status": "RECORDED" if event is not None else "UNKNOWN"},
                           "physical_onset": {"status": "UNKNOWN", "transition": None, "evidence": []},
                           "visible_onset": {"status": "PENDING", "transition": None, "evidence": []},
                           "effect_duration": {"status": "UNKNOWN", "transition_range": None},
                           "ignore_interval": {"status": "PENDING_PROTOCOL", "transition_range": None}},
        "boundaries": copy.deepcopy(inspection.get("boundaries")),
        "media_provenance": copy.deepcopy(inspection.get("media_provenance", {"status": "UNKNOWN"})),
        "native_media": copy.deepcopy(inspection.get("native_media", {"status": "UNKNOWN_LEGACY_NATIVE256_NOT_RECORDED"})),
        "task_outcome": copy.deepcopy(inspection.get("task_outcome", {"actual_terminal_success": "UNKNOWN"})),
        "clock_binding": copy.deepcopy(inspection.get("clock_binding", {"status": "UNKNOWN"})),
        "supervision": {"status": "PENDING", "legacy_arrays": inspection.get("legacy_label_dataset"),
                        "legacy_array_interpretation": "HISTORICAL_FIXED_INTERVAL_NOT_APPROVED_ONSET",
                        "valid_mask": "PENDING", "approved_protocol": None,
                        "training_eligible": False},
        "accepted_sets": {"engineering_ledger_membership": evidence.get("engineering_ledger_membership", "UNKNOWN"),
                          "training_accepted": False},
        "source_annotation_semantics": "official nominal skill/time annotations, not observed disturbed task success",
        "nominal_pair": evidence.get("nominal_pair", {"status": "PENDING_SAME_PARENT_MEDIA_AND_TIME_BINDING"}),
        "human_qa": evidence.get("human_qa", "UNKNOWN_NOT_INFERRED_FROM_ENGINEERING_PASS"),
        "historical_event_metadata_preserved": metadata.get("event", {}),
    }
    if approved_supervision is not None:
        # This function accepts a supplied versioned decision. It does not approve
        # a protocol, manufacture onset, or build labels from a clipped old mask.
        result["supervision"] = copy.deepcopy(approved_supervision)
    result["release_validation"] = validate_release(result)
    return result


def validate_split_consistency(records: list[dict[str, Any]]) -> dict[str, Any]:
    tasks, parents, conflicts, pending = {}, {}, [], []
    for row in records:
        split = str(row.get("split", "UNKNOWN")).upper()
        if split not in {"TRAIN", "VAL", "TEST"}:
            pending.append(row.get("execution_id", "UNKNOWN"))
            continue
        for key, values in (("task", tasks), ("canonical_parent", parents)):
            identity = row.get(key)
            if not identity:
                pending.append(row.get("execution_id", "UNKNOWN"))
                continue
            values.setdefault(identity, set()).add(split)
    for category, values in (("TASK", tasks), ("PARENT", parents)):
        for identity, splits in values.items():
            if len(splits) > 1:
                conflicts.append({"kind": category, "identity": identity, "splits": sorted(splits)})
    return {"consistent": not conflicts, "release_ready": not conflicts and not pending,
            "conflicts": conflicts, "unassigned_records": sorted(set(pending))}


def validate_release(manifest: dict[str, Any]) -> dict[str, Any]:
    """Fail closed; engineering Full remains usable even when release is blocked."""
    blockers = []
    identity, engineering = manifest.get("identity", {}), manifest.get("engineering", {})
    for key in ("execution_id", "task", "family", "canonical_parent", "full_sha256", "source_sha256"):
        if not identity.get(key): blockers.append("IDENTITY_MISSING_" + key.upper())
    for key in ("full_sha256", "source_sha256"):
        value = identity.get(key, "")
        if value and (len(value) != 64 or any(c not in "0123456789abcdef" for c in value.lower())):
            blockers.append("INVALID_SHA256_" + key.upper())
    for key in ("full_completion", "independent_readback", "content_dedup"):
        if engineering.get(key) != "PASS": blockers.append("ENGINEERING_" + key.upper())
    if not engineering.get("small_array_integrity", {}).get("pass", False):
        blockers.append("SMALL_ARRAY_INTEGRITY")
    boundary = manifest.get("boundaries")
    if not boundary or not boundary.get("engineering_window", {}).get("pass", False):
        blockers.append("EVENT_WINDOW_CONTRACT")
    if identity.get("official_source_membership") != "VERIFIED_COMPOSITE_PRETRAIN_HUMAN":
        blockers.append("SOURCE_MEMBERSHIP")
    split = str(identity.get("split", "UNKNOWN")).upper()
    if split not in {"TRAIN", "VAL"}: blockers.append("SPLIT_UNFROZEN")
    if identity.get("global_split_consistency") != "PASS": blockers.append("GLOBAL_SPLIT_CONSISTENCY")
    scope = str(identity.get("scope", "UNKNOWN")).upper()
    if split == "TRAIN" and scope in {"VAL_PROBE", "LEGACY_VALID", "TRAIN_PROBE"}:
        blockers.append("PROBE_OR_LEGACY_NOT_TRAIN_ADMITTED")
    if split == "TRAIN" and scope != "FORMAL_TRAIN":
        blockers.append("FORMAL_TRAIN_ADMISSION_NOT_ESTABLISHED")
    if split == "VAL" and scope != "FORMAL_VAL":
        blockers.append("FORMAL_VAL_ASSIGNMENT_NOT_ESTABLISHED")
    if str(identity.get("verification_split", "UNKNOWN")).upper() == "VAL" and split == "TRAIN":
        if identity.get("shared_core_training_authorization") != "EXPLICIT_VERSIONED_APPROVAL":
            blockers.append("PROTECTED_VERIFICATION_VAL")
    if identity.get("target_domain") is True: blockers.append("TARGET_PROTECTED")
    labels = manifest.get("supervision", {})
    # A 17-frame engineering clip does not validate the Loader's selected
    # 8-transition windows. Recompute the five boundary checks from frame data.
    from rpcl_window_context_v1 import validate_window_context
    try:
        context = labels.get("realized_window_context")
        validate_window_context(context)
        if (context.get("execution_id") != identity.get("execution_id")
                or context.get("full_sha256") != identity.get("full_sha256")
                or not identity.get("execution_id") or not identity.get("full_sha256")):
            raise ValueError("WINDOW_FULL_IDENTITY_MISMATCH")
        camera = manifest.get("media_provenance", {}).get("disturbed_render", {}).get("camera")
        if not camera or any(context['frames'][i]['camera'] != camera
                             for w in context['windows'] for i in range(w['start'], w['end'] + 1)):
            raise ValueError("WINDOW_MEDIA_CAMERA_MISMATCH")
    except (ValueError, TypeError, KeyError) as error:
        blockers.append("REALIZED_WINDOW_CONTEXT:" + str(error))
    if labels.get("status") != "APPROVED": blockers.append("SCIENTIFIC_LABEL_PROTOCOL_PENDING")
    protocol = labels.get("approved_protocol") or {}
    if not all(protocol.get(k) for k in ("version", "sha256", "decision_evidence")):
        blockers.append("APPROVED_LABEL_PROTOCOL_EVIDENCE_MISSING")
    if labels.get("valid_mask") != "VERIFIED": blockers.append("VALID_MASK_PENDING")
    if labels.get("label_binding") != "VERIFIED_INDEPENDENTLY": blockers.append("LABEL_BINDING_PENDING")
    if labels.get("label_origin") in {None, "legacy_fixed_interval", "boundary_clipped_legacy"}:
        blockers.append("LEGACY_LABEL_NOT_APPROVED_SUPERVISION")
    temporal = labels.get("temporal_evidence") or {}
    count = boundary.get("transition_count") if boundary else None
    # Evidence is supplied by independent annotation; no onset is inferred here.
    for name in ("injection_transition", "first_visible_transition", "positive_end_transition"):
        record = temporal.get(name) or {}
        value, digest = record.get("transition"), record.get("evidence_sha256")
        limit = count
        if name == "positive_end_transition":
            convention = protocol.get("positive_end_convention")
            if convention not in {"inclusive", "exclusive"}:
                blockers.append("POSITIVE_END_CONVENTION_NOT_IN_APPROVED_PROTOCOL")
            if convention == "exclusive" and type(count) is int:
                limit = count + 1
        if (type(value) is not int or type(limit) is not int or not 0 <= value < limit
                or record.get("status") != "VERIFIED"
                or not record.get("evidence_path") or not isinstance(digest, str)
                or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)):
            blockers.append("TEMPORAL_EVIDENCE_MISSING_OR_INVALID:" + name)
    if manifest.get("media_provenance", {}).get("status") != "VERIFIED_SOURCE_RENDER_PREPROCESS_CLOCK_BINDING":
        blockers.append("MEDIA_PROVENANCE_PENDING")
    elif not validate_media_mapping(manifest["media_provenance"]).get("evidence_complete"):
        blockers.append("MEDIA_PROVENANCE_INCOMPLETE_OR_INCONSISTENT")
    if manifest.get("nominal_pair", {}).get("status") != "VERIFIED_SAME_PARENT_TASK_STAGE":
        blockers.append("NOMINAL_PAIR_PENDING")
    return {"eligible": not blockers, "blockers": blockers,
            "engineering_rejected_by_release_blockers": False,
            "human_qa_pass_fabricated": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hdf5", required=True)
    parser.add_argument("--identity", required=True, help="JSON with actual execution and verified evidence")
    parser.add_argument("--subtasks", help="Optional official segment-list JSON")
    parser.add_argument("--nominal-source", help="Optional already verified small arrays and media binding JSON")
    parser.add_argument("--output", required=True, help="New derivative; never an original Full or Ledger")
    args = parser.parse_args()
    out = Path(args.output)
    if out.exists(): raise FileExistsError("REFUSE_TO_OVERWRITE_DERIVED_RECORD")
    inspection = inspect_hdf5(args.hdf5,
        json.loads(Path(args.subtasks).read_text()) if args.subtasks else None,
        json.loads(Path(args.nominal_source).read_text()) if args.nominal_source else None)
    result = build_sidecar(inspection, json.loads(Path(args.identity).read_text()))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x") as stream: json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps({"output": str(out), "training_eligible": result["release_validation"]["eligible"],
                      "release_blockers": result["release_validation"]["blockers"]}))


if __name__ == "__main__":
    main()
