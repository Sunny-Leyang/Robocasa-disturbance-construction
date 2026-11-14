import json
from pathlib import Path
import tempfile
import unittest

import h5py
import numpy as np

from rpcl_generation_v2 import VERSION
from rpcl_v2_artifacts import validated_contract


class FullContractTest(unittest.TestCase):
    def test_evidence_only_checks_recorded_alignment(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.hdf5"
            plan = dict(event_transition=1, frame_start=0, frame_end_exclusive=4,
                        subtask_start=0, subtask_end_exclusive=4)
            metadata = {
                "event": {"intervention_frame": 1},
                "generation_protocol_v2": {
                    "version": VERSION, "full_rollout_required": True,
                    "injection_transition": 1, "plan": plan,
                    "execution_id": "fixture", "test_contract_sha256": "fixture",
                },
            }
            with h5py.File(path, "w") as full:
                full["metadata_json"] = json.dumps(metadata)
                for key in ("rgb", "state", "subtask_idx",
                            "annotation.human.subtask_stage"):
                    full[key] = np.zeros(4)
                full["timestamps"] = np.arange(4)
                for key in ("action", "embodied_state", "verification_labels",
                            "disturbance_labels"):
                    full[key] = np.zeros(3)
            actual, _, receipt = validated_contract(path, evidence_only=True)
            self.assertEqual(actual, metadata)
            self.assertIsNone(receipt)
            with h5py.File(path, "r+") as full:
                full["timestamps"][2] = 1
            with self.assertRaisesRegex(ValueError, "NONMONOTONIC_TIMESTAMPS"):
                validated_contract(path, evidence_only=True)
