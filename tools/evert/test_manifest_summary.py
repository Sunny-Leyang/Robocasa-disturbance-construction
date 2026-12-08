"""Exercise manifest identity checks without production artifacts or a simulator."""
import json
from pathlib import Path
import tempfile
import unittest

from manifest_summary import SCHEMA, summarize


def sample(split, task, suffix, parent):
    return {
        "family": "D4",
        "env_id": task,
        "split": split,
        "parent_source_id": parent,
        "episode_id": "episode-" + suffix,
        "recipe_key": "recipe-" + suffix,
        "hdf5_path": suffix + ".h5",
        "artifact_sha256": suffix,
    }


class ManifestIdentityTests(unittest.TestCase):
    def run_summary(self, train, val):
        with tempfile.TemporaryDirectory() as directory:
            paths = []
            for split, rows in (("train", train), ("val", val)):
                path = Path(directory) / f"{split}_manifest.json"
                path.write_text(json.dumps({"schema": SCHEMA, "sequences": rows}))
                paths.append(path)
            return summarize(*paths)

    def test_independent_recipes_can_share_a_training_parent(self):
        train = [sample("TRAIN", "a", "1", "p"), sample("TRAIN", "a", "2", "p")]
        summary = self.run_summary(train, [sample("VAL", "b", "3", "q")])
        self.assertTrue(summary["manifest_checks_passed"])
        self.assertEqual((summary["rows"], summary["unique_parents"]), (3, 2))

    def test_duplicates_and_leakage_are_counted_independently(self):
        row = sample("TRAIN", "a", "1", "p")
        summary = self.run_summary([row, row], [sample("VAL", "b", "2", "p")])
        self.assertFalse(summary["manifest_checks_passed"])
        self.assertEqual(summary["cross_split_shared_ids"]["parent_source_id"], 1)
        self.assertEqual(summary["within_split_excess_rows"]["train"]["recipe_key"], 1)

    def test_wrong_split_or_invalid_row_is_not_a_valid_summary(self):
        row = sample("VAL", "a", "1", "p")
        self.assertFalse(self.run_summary([row], [])["manifest_checks_passed"])
        del row["env_id"]
        with self.assertRaisesRegex(ValueError, "env_id"):
            self.run_summary([row], [])


if __name__ == "__main__":
    unittest.main()
