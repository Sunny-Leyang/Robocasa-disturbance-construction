"""Offline checks for recipe selection and task-level result publication."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import generate


class RecipeCommandTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.inputs = root / "inputs"
        self.inputs.mkdir()
        self.outputs = root / "outputs"
        self.config = {"schema": generate.SCHEMA, "reserve_gib": 0}
        self.job = {"task": "FixtureTask", "family": "D4", "split": "VAL", "episode": 7,
                    "event": 11, "parent": "fixture/7", "source_pin": {"task": "FixtureTask", "episode_index": 7}}
        self.job_id = self.job["id"] = generate.fingerprint(self.job)
        self.run_dir = self.outputs / self.job["task"] / self.job_id
        self.work = self.run_dir / ".replay"
        self.artifact = self.work / "samples" / "D4" / self.job_id / "episode.hdf5"
        self.write(self.inputs / "CONFIG.json", self.config)
        self.write(self.inputs / "TASK_SPLIT.json", {"owners": [self.job]})
        self.write(self.inputs / "QUEUE.json", {"jobs": [self.job]})

    @staticmethod
    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    def test_list_and_setup(self):
        cli = [sys.executable, generate.__file__, "--inputs", str(self.inputs)]
        listing = subprocess.check_output(cli + ["--list"], text=True).splitlines()
        self.assertEqual(listing[1].split("\t"), ["FixtureTask", "D4", "VAL", "7", "11", self.job_id])
        args = cli + ["--job", self.job_id, "--out-root", str(self.outputs)]
        receipt = json.loads(subprocess.check_output(args, text=True))
        self.assertEqual(receipt["input_sha256"]["QUEUE.json"],
                         hashlib.sha256((self.inputs / "QUEUE.json").read_bytes()).hexdigest())
        self.assertEqual(generate.read(self.work / "QUEUE.json")["jobs"], [self.job])
        self.assertFalse((self.run_dir / "episode.hdf5").exists())
        self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)

    def test_list_by_task(self):
        cli = [sys.executable, generate.__file__, "--inputs", str(self.inputs)]
        other = dict(self.job, task="AnotherTask")
        self.write(self.inputs / "QUEUE.json", {"jobs": [other, self.job]})
        selected = subprocess.check_output(cli + ["--list", "--task", self.job["task"]], text=True)
        self.assertEqual([line.split("\t")[0] for line in selected.splitlines()], ["task", self.job["task"]])
        wrong_action = subprocess.run(cli + ["--job", self.job_id, "--task", "FixtureTask"], capture_output=True)
        self.assertNotEqual(wrong_action.returncode, 0)
        self.assertIn(b"--task filters --list", wrong_action.stderr)

    def test_job_integrity_before_creating_output(self):
        self.job["event"] += 1
        self.write(self.inputs / "QUEUE.json", {"jobs": [self.job]})
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            generate.stage(self.inputs, self.outputs, self.job_id, by_task=True)
        self.assertFalse(self.outputs.exists())

    def exercise_validation(self, physical_status):
        # These receipts exercise the command plumbing, without simulating robot physics.
        def pipeline(argv, check):
            command = argv[4]
            if command == "check":
                check_dir = self.work / "checks" / (self.job_id + "_" + generate.fingerprint(self.config)[:10])
                self.write(check_dir / "RESULT.json", {"status": "CPU_CONTINUITY_AND_GEOMETRY_PASS"})
            elif command == "generate":
                self.artifact.parent.mkdir(parents=True)
                self.artifact.write_bytes(b"fixture")
                self.write(self.artifact.with_name("RESULT.json"), {"full_official_horizon": True,
                           "status": "GENERATED_ONSET_VALID", "hdf5_sha256": "fixture-digest"})
            elif command == "physical-readback":
                self.write(self.artifact.with_name("PHYSICAL_READBACK.json"),
                           {"status": physical_status, "artifact_sha256": "fixture-digest"})
            elif command == "validate":
                self.write(self.work / "train_manifest.json", {"sequences": []})
                self.write(self.work / "val_manifest.json", {"sequences": [{
                    "episode_id": "fixture", "parent_source_id": self.job["parent"],
                    "hdf5_path": str(self.artifact), "artifact_sha256": "fixture-digest"}]})
            else:
                self.fail(f"Unexpected pipeline command {command}")

        with patch.object(generate.subprocess, "run", side_effect=pipeline), contextlib.redirect_stdout(io.StringIO()):
            generate.run_recipe(self.inputs, self.outputs, self.job_id, "validate", by_task=True)

    def test_admitted_outputs_use_relative_links(self):
        self.exercise_validation("PHYSICAL_READBACK_PASS")
        for name in ["episode.hdf5", "RESULT.json", "PHYSICAL_READBACK.json", "train_manifest.json", "val_manifest.json"]:
            link = self.run_dir / name
            self.assertTrue(link.is_symlink() and link.is_file())
            self.assertFalse(link.readlink().is_absolute())
        manifest_path = generate.read(self.run_dir / "val_manifest.json")["sequences"][0]["hdf5_path"]
        self.assertTrue((self.run_dir / "episode.hdf5").samefile(manifest_path))

    def test_review_preserves_receipt_without_publishing(self):
        with self.assertRaisesRegex(ValueError, "Readback requires review"):
            self.exercise_validation("REQUIRES_PHYSICAL_REVIEW")
        self.assertTrue(self.artifact.with_name("PHYSICAL_READBACK.json").is_file())
        self.assertEqual(list(self.run_dir.iterdir()), [self.work])


if __name__ == "__main__":
    unittest.main()
