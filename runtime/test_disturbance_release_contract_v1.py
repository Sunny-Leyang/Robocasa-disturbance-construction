"""Simulator-independent boundary, media lineage and release-state regressions."""
import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from disturbance_release_contract_v1 import (
    build_sidecar, inspect_boundaries, inspect_hdf5,
    validate_media_mapping, validate_release, validate_split_consistency,
)
from disturbance_training_manifest_v1 import guard_disturbance_manifest
from test_rpcl_window_context_v1 import fixture as window_context_fixture


def segments():
    return [{"start": 0, "end_exclusive": 30, "idx": 0, "name": "PickPlace", "stage": "pick"},
            {"start": 30, "end_exclusive": 70, "idx": 1, "name": "Navigate", "stage": "navigate"}]


def identity():
    return dict(execution_id="synthetic-test-only", task="SyntheticPick", family="D1",
                canonical_parent="synthetic-parent", full_sha256="a" * 64, source_sha256="b" * 64,
                full_completion="PASS", independent_readback="PASS", content_dedup="PASS",
                official_source_membership="VERIFIED_COMPOSITE_PRETRAIN_HUMAN",
                global_split_consistency="PASS", split="TRAIN", scope="FORMAL_TRAIN",
                engineering_ledger_membership="PASS", verification_split="TRAIN",
                nominal_pair={"status": "VERIFIED_SAME_PARENT_TASK_STAGE"})


def media():
    return {"status": "VERIFIED_SOURCE_RENDER_PREPROCESS_CLOCK_BINDING",
            "official_source": {"shape_hwc": [256, 256, 3], "camera": "right", "evidence_sha256": "c" * 64},
            "disturbed_render": {"representation": "direct_simulator_render", "camera": "right",
                                 "evidence_sha256": "d" * 64, "model_camera_binding_sha256": "e" * 64},
            "processing": {"source_kind": "disturbed_render", "operation": "identity",
                           "input_hw": [368, 640], "output_hw": [368, 640]},
            "clock_mapping": {"mapping_path": "/synthetic-test-only/mapping.json", "evidence_sha256": "f" * 64,
                              "basis": "measured_native_and_media_timestamps",
                              "native_time_to_media_pts_verified": True}}


def inspection():
    return {"event": 20, "metadata": {"event": {"intervention_frame": 20}},
            "small_array_integrity": {"pass": True, "errors": []},
            "legacy_label_dataset": "disturbance_labels",
            "boundaries": inspect_boundaries(70, 20, segments(), list(range(20, 36))),
            "media_provenance": media(), "task_outcome": {"actual_terminal_success": "UNKNOWN"}}


def synthetic_temporal_evidence():
    return {name: dict(transition=value, status="VERIFIED", evidence_sha256="d"*64,
                       evidence_path="/SYNTHETIC_TEST_ONLY/temporal.json")
            for name,value in [("injection_transition",20), ("first_visible_transition",21),
                               ("positive_end_transition",22)]}


class BoundaryTests(unittest.TestCase):
    def test_mask_crossing_does_not_imply_event_clip_crossing(self):
        r = inspect_boundaries(70, 20, segments(), list(range(20, 36)))
        self.assertTrue(r["engineering_window"]["pass"])
        self.assertEqual(r["engineering_window"]["frame_range"], [12, 29])
        self.assertEqual(r["legacy_positive_mask"]["quarantined_indices"], list(range(29, 36)))
        self.assertEqual(r["legacy_positive_mask"]["indices_outside_event_subtask_by_start_frame_only"], list(range(30, 36)))
        self.assertFalse(r["legacy_positive_mask"]["diagnostic_is_approved_label"])

    def test_eight_transitions_mean_nine_frames(self):
        r = inspection()["boundaries"]["model_input"]
        self.assertEqual((r["transitions"], r["frames"]), (8, 9))
        self.assertEqual(len(r["windows_in_engineering_clip"]), 9)
        self.assertEqual(r["crossing_count"], 0)

    def test_actual_intervention_not_inferred_from_label_span(self):
        r = inspection()["boundaries"]
        self.assertEqual(r["intervention"]["status"], "UNKNOWN_NOT_INFERRED_FROM_LABEL_DURATION")
        self.assertIsNone(r["intervention"]["frame_range"])

    def test_recorded_intervention_can_cross_even_when_event_is_legal(self):
        r = inspect_boundaries(70, 20, segments(), [], intervention_span=[20, 34])
        self.assertTrue(r["engineering_window"]["pass"])
        self.assertFalse(r["intervention"]["single_subtask"])

    def test_single_bad_terminal_endpoint_is_detected(self):
        r = inspect_boundaries(70, 20, segments(), [29])
        self.assertEqual(r["legacy_positive_mask"]["quarantined_indices"], [29])
        self.assertEqual(r["legacy_positive_mask"]["indices_outside_event_subtask_by_start_frame_only"], [])

    def test_holes_in_old_mask_are_retained(self):
        r = inspect_boundaries(70, 20, segments(), [20, 21, 25])
        self.assertEqual(r["legacy_positive_mask"]["transition_ranges"], [[20, 22], [25, 26]])

    def test_window_outside_episode_not_clipped_to_pass(self):
        r = inspect_boundaries(70, 3, segments(), [3])
        self.assertEqual(r["engineering_window"]["frame_range"], [-5, 12])
        self.assertFalse(r["engineering_window"]["pass"])

    def test_navigate_can_exist_but_not_inject(self):
        r = inspect_boundaries(70, 45, segments(), [45])
        self.assertTrue(r["engineering_window"]["single_subtask"])
        self.assertFalse(r["engineering_window"]["legal_pick_or_place"])

    def test_numeric_stage_not_guessed(self):
        r = inspect_boundaries(70, 20, [{"start": 0, "end_exclusive": 70, "stage": 1}], [20])
        self.assertFalse(r["engineering_window"]["legal_pick_or_place"])

    def test_overlapping_source_segments_fail(self):
        with self.assertRaisesRegex(ValueError, "OVERLAPPING"):
            inspect_boundaries(70, 20, [{"start": 0, "end_exclusive": 30},
                                        {"start": 29, "end_exclusive": 70}], [])

    def test_terminal_frame_is_not_a_transition(self):
        with self.assertRaisesRegex(ValueError, "VALID_TRANSITION"):
            inspect_boundaries(70, 69, segments(), [])


class ReleaseTests(unittest.TestCase):
    def test_engineering_pass_is_not_training_accepted(self):
        result = build_sidecar(inspection(), identity())
        self.assertEqual(result["engineering"]["full_completion"], "PASS")
        self.assertFalse(result["accepted_sets"]["training_accepted"])
        self.assertFalse(result["release_validation"]["eligible"])
        self.assertIn("SCIENTIFIC_LABEL_PROTOCOL_PENDING", result["release_validation"]["blockers"])

    def test_injection_is_not_visible_or_physical_onset(self):
        result = build_sidecar(inspection(), identity())
        event = result["event_evidence"]
        self.assertEqual(event["intervention"]["transition"], 20)
        self.assertIsNone(event["physical_onset"]["transition"])
        self.assertIsNone(event["visible_onset"]["transition"])

    def test_unknown_runtime_success_not_taken_from_source_success(self):
        x = inspection()
        x["task_outcome"] = {"actual_terminal_success": "UNKNOWN", "source_terminal_reward": 1,
                              "stored_terminal_reward": 1}
        r = build_sidecar(x, identity())
        self.assertEqual(r["task_outcome"]["actual_terminal_success"], "UNKNOWN")

    def test_scope_does_not_reclassify_probe_or_legacy(self):
        for scope in ["VAL_PROBE", "TRAIN_PROBE", "LEGACY_VALID"]:
            item = identity(); item["scope"] = scope
            result = build_sidecar(inspection(), item)
            self.assertEqual(result["identity"]["scope"], scope)
            self.assertIn("PROBE_OR_LEGACY_NOT_TRAIN_ADMITTED", result["release_validation"]["blockers"])

    def test_no_human_qa_pass_fabricated(self):
        result = build_sidecar(inspection(), identity())
        self.assertNotEqual(result["human_qa"], "PASS")
        self.assertFalse(result["release_validation"]["human_qa_pass_fabricated"])

    def test_global_unassigned_split_blocks_release(self):
        item = identity(); item["split"] = "SPLIT_UNASSIGNED"
        self.assertIn("SPLIT_UNFROZEN", build_sidecar(inspection(), item)["release_validation"]["blockers"])

    def test_verification_val_protected_from_shared_train(self):
        item = identity(); item["verification_split"] = "VAL"
        self.assertIn("PROTECTED_VERIFICATION_VAL", build_sidecar(inspection(), item)["release_validation"]["blockers"])

    def test_target_is_protected(self):
        item = identity(); item["target_domain"] = True
        self.assertIn("TARGET_PROTECTED", build_sidecar(inspection(), item)["release_validation"]["blockers"])

    def test_legacy_clipped_mask_not_an_approved_new_label(self):
        labels = {"status": "APPROVED", "approved_protocol": {"version": "synthetic-only", "sha256": "c" * 64,
                                                                 "decision_evidence": "synthetic-test-only"},
                  "valid_mask": "VERIFIED", "label_binding": "VERIFIED_INDEPENDENTLY",
                  "label_origin": "boundary_clipped_legacy"}
        r = build_sidecar(inspection(), identity(), labels)
        self.assertIn("LEGACY_LABEL_NOT_APPROVED_SUPERVISION", r["release_validation"]["blockers"])

    def test_explicit_synthetic_fully_bound_protocol_can_pass(self):
        labels = {"status": "APPROVED", "approved_protocol": {"version": "SYNTHETIC_TEST_ONLY", "sha256": "c" * 64,
                                                                 "decision_evidence": "SYNTHETIC_TEST_ONLY",
                                                                 "positive_end_convention": "inclusive"},
                  "valid_mask": "VERIFIED", "label_binding": "VERIFIED_INDEPENDENTLY",
                  "label_origin": "SYNTHETIC_TEST_APPROVED_ONSET",
                  "realized_window_context": window_context_fixture(),
                  "temporal_evidence": synthetic_temporal_evidence()}
        r = build_sidecar(inspection(), identity(), labels)
        self.assertTrue(r["release_validation"]["eligible"])
        self.assertFalse(r["accepted_sets"]["training_accepted"])


class MediaAndSplitTests(unittest.TestCase):
    def test_explicit_identity_render_is_not_resized_source(self):
        result = validate_media_mapping(media())
        self.assertTrue(result["evidence_complete"])
        self.assertFalse(result["image_content_or_projection_equivalence_claimed"])

    def test_direct_render_cannot_claim_official_preprocessing(self):
        x = media(); x["processing"]["source_kind"] = "official_source_mp4"
        self.assertIn("DIRECT_RENDER_MISREPRESENTED_AS_OFFICIAL_MEDIA_PREPROCESS", validate_media_mapping(x)["errors"])

    def test_equal_frame_counts_do_not_establish_clocks(self):
        x = media(); x["clock_mapping"]["basis"] = "equal_frame_count_only"
        self.assertFalse(validate_media_mapping(x)["evidence_complete"])

    def test_letterbox_shape_is_not_a_stretched_widescreen(self):
        x = media(); x["processing"] = {"operation": "letterbox", "source_kind": "disturbed_render",
                                         "input_hw": [256, 256], "output_hw": [368, 640],
                                         "resize_hw": [368, 368], "padding_top_bottom_left_right": [0, 0, 136, 136]}
        self.assertTrue(validate_media_mapping(x)["evidence_complete"])
        x["processing"]["resize_hw"] = [368, 640]
        x["processing"]["padding_top_bottom_left_right"] = [0, 0, 0, 0]
        self.assertIn("NONUNIFORM_RESIZE_STRETCH", validate_media_mapping(x)["errors"])

    def test_mismatched_cameras_block(self):
        x = media(); x["disturbed_render"]["camera"] = "left"
        self.assertIn("NOMINAL_DISTURBED_CAMERA_ID_MISMATCH", validate_media_mapping(x)["errors"])

    def test_shared_task_cannot_cross_family_split(self):
        r = validate_split_consistency([{"execution_id": "a", "task": "A", "canonical_parent": "p1", "family": "D1", "split": "train"},
                                        {"execution_id": "b", "task": "A", "canonical_parent": "p2", "family": "D3", "split": "val"}])
        self.assertFalse(r["consistent"])
        self.assertEqual(r["conflicts"][0]["kind"], "TASK")

    def test_nominal_failure_parent_cannot_cross_split(self):
        r = validate_split_consistency([{"task": "A", "canonical_parent": "p", "kind": "nominal", "split": "train"},
                                        {"task": "B", "canonical_parent": "p", "kind": "failure", "split": "val"}])
        self.assertFalse(r["consistent"])
        self.assertEqual(r["conflicts"][0]["kind"], "PARENT")

    def test_unassigned_is_pending_not_proven_leak(self):
        r = validate_split_consistency([{"execution_id": "a", "task": "A", "canonical_parent": "p", "split": "SPLIT_UNASSIGNED"}])
        self.assertTrue(r["consistent"])
        self.assertFalse(r["release_ready"])


class Hdf5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import h5py
        except ImportError:
            raise unittest.SkipTest("h5py absent in local interpreter; execute in original CPU container")

    def test_real_hdf5_shapes_aliases_alignment_without_rgb_read(self):
        import h5py
        import numpy as np
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic-test-only.hdf5"
            with h5py.File(path, "x") as h5:
                h5.create_dataset("rgb", shape=(70, 368, 640, 3), dtype="u1", chunks=(1, 368, 640, 3))
                h5["state"] = np.zeros((70, 4))
                h5["action"] = np.zeros((69, 8))
                h5["embodied_state"] = np.zeros((69, 26))
                h5["timestamps"] = np.arange(70) * .05
                h5["subtask_idx"] = np.r_[np.zeros(30), np.ones(40)]
                h5["annotation.human.subtask_stage"] = np.array([b"pick"] * 30 + [b"navigate"] * 40)
                labels = np.zeros(69); labels[20:36] = 1
                h5["disturbance_labels"] = labels
                h5["disturbance_label"] = labels
                h5["metadata_json"] = json.dumps({"event": {"intervention_frame": 20}})
                h5["source_next.reward"] = np.r_[np.zeros(69), 1.]
                h5["next.reward"] = np.r_[np.zeros(69), 1.]
            r = inspect_hdf5(path, nominal_source={"actions": np.zeros((69, 8)), "timestamps": np.arange(70) * .05})
            self.assertTrue(r["small_array_integrity"]["pass"])
            self.assertTrue(r["boundaries"]["engineering_window"]["pass"])
            self.assertEqual(r["source_alignment"], {"actions": "PASS_EXACT", "timestamps": "PASS_EXACT"})
            self.assertEqual(r["task_outcome"]["actual_terminal_success"], "UNKNOWN")
            self.assertEqual(r["task_outcome"]["source_terminal_reward"], 1.)
            self.assertIn("RGB not read", r["read_scope"])
            with h5py.File(path, "r+") as h5:
                h5["disturbance_label"][0] = 1
            self.assertIn("LEGACY_LABEL_ALIAS_MISMATCH", inspect_hdf5(path)["small_array_integrity"]["errors"])


class HistoricalBoundaryTests(unittest.TestCase):
    def test_eleven_actual_historical_crossing_records(self):
        path = Path(os.environ.get("RPCL_HISTORICAL_BOUNDARY_RECORDS",
                    Path(__file__).resolve().parents[2] / "history" / "BOUNDARY_RECORDS.v1.json"))
        if not path.exists():
            self.skipTest("Set RPCL_HISTORICAL_BOUNDARY_RECORDS to preserved live audit fixture")
        rows = json.loads(path.read_text())
        self.assertEqual(len(rows), 11)
        for row in rows:
            with self.subTest(execution_id=row["execution_id"]):
                result = inspect_boundaries(row["frame_count"], row["event"],
                    [row["source_segment"]], row["positive_transition_indices"],
                    event_window=row["event17_frame_range_half_open"])
                self.assertTrue(result["engineering_window"]["pass"])
                self.assertTrue(result["legacy_positive_mask"]["crosses_subtask_by_transition_endpoints"])
                self.assertEqual(result["model_input"]["crossing_count"], 0)
                diagnostic = result["legacy_positive_mask"]["diagnostic_boundary_contained_indices"]
                after = inspect_boundaries(row["frame_count"], row["event"], [row["source_segment"]], diagnostic)
                self.assertFalse(after["legacy_positive_mask"]["crosses_subtask_by_transition_endpoints"])
                self.assertFalse(after["legacy_positive_mask"]["diagnostic_is_approved_label"])
                self.assertEqual(after["legacy_positive_mask"]["training_status"], "PENDING_SCIENTIFIC_LABEL_PROTOCOL")
                self.assertEqual(after["event_transition"], row["event"])


class ManifestGateTests(unittest.TestCase):
    def _write(self, root, *, approved=False):
        labels = None
        if approved:
            labels = {"status": "APPROVED", "approved_protocol": {"version": "SYNTHETIC_ONLY", "sha256": "c" * 64,
                                                                     "decision_evidence": "SYNTHETIC_ONLY",
                                                                     "positive_end_convention": "inclusive"},
                      "valid_mask": "VERIFIED", "label_binding": "VERIFIED_INDEPENDENTLY",
                      "label_origin": "SYNTHETIC_TEST_APPROVED_ONSET",
                      "realized_window_context": window_context_fixture(),
                      "temporal_evidence": synthetic_temporal_evidence()}
        sidecar = build_sidecar(inspection(), identity(), labels)
        sidecar_path = root / "synthetic-sidecar.json"
        sidecar_path.write_text(json.dumps(sidecar))
        row = {key: sidecar["identity"][key] for key in ("execution_id", "task", "family", "canonical_parent", "full_sha256", "split")}
        row.update(disturbance_release_sidecar=sidecar_path.name,
                   disturbance_release_sha256=hashlib.sha256(sidecar_path.read_bytes()).hexdigest())
        path = root / "synthetic-manifest.json"
        path.write_text(json.dumps([row]))
        return path, sidecar_path, row

    def test_current_pending_full_cannot_enter_disturbance_loader(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, _, _ = self._write(Path(tmp))
            with self.assertRaisesRegex(ValueError, "RELEASE_BLOCKED"):
                guard_disturbance_manifest(path, approved_protocol_sha256="c" * 64)

    def test_per_sample_sha_cannot_be_bypassed_by_stored_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, sidecar, _ = self._write(Path(tmp), approved=True)
            sidecar.write_text(sidecar.read_text() + " ")
            with self.assertRaisesRegex(ValueError, "SHA_MISMATCH"):
                guard_disturbance_manifest(path, approved_protocol_sha256="c" * 64)

    def test_approved_protocol_must_match_training_configuration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, _, _ = self._write(Path(tmp), approved=True)
            with self.assertRaisesRegex(ValueError, "CONFIG_PROTOCOL_SHA_MISMATCH"):
                guard_disturbance_manifest(path, approved_protocol_sha256="a" * 64)

    def test_explicit_synthetic_approved_manifest_can_pass_metadata_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path, _, _ = self._write(Path(tmp), approved=True)
            self.assertEqual(len(guard_disturbance_manifest(path, approved_protocol_sha256="c" * 64)), 1)


if __name__ == "__main__":
    unittest.main()
