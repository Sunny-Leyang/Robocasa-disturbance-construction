"""Count published EVERT manifest entries and check their recorded identities."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys


SCHEMA = "evert_disturbance_hybrid_v1"
UNIQUE = ("recipe_key", "episode_id", "hdf5_path", "artifact_sha256")


def summarize(train, val):
    counts = {}
    keys = {}
    manifest_errors = []
    owners = {}
    inputs = {"train": train, "val": val}
    for split, path in inputs.items():
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        manifest = json.loads(raw)
        if manifest["schema"] != SCHEMA or not isinstance(manifest["sequences"], list):
            raise ValueError(f"{path}: expected {SCHEMA} sequences")
        families, tasks = Counter(), Counter()
        keys[split] = {name: Counter() for name in (*UNIQUE, "env_id", "parent_source_id")}
        for i, row in enumerate(manifest["sequences"]):
            for name in ("family", "split", *keys[split]):
                if not isinstance(row.get(name), str) or not row[name].strip():
                    raise ValueError(f"{split} row {i}: missing or invalid {name}")
            if row["split"] != split.upper():
                manifest_errors.append(f"{split} row {i}: declared split {row['split']}")
            family, task = row["family"], row["env_id"]
            if owners.setdefault(task, family) != family:
                manifest_errors.append(f"{split} row {i}: conflicting family for {task}")
            families[family] += 1
            tasks[task] += 1
            for name, counter in keys[split].items():
                counter[row[name]] += 1
        counts[split] = dict(sha256=digest, count=len(manifest["sequences"]), by_family=dict(families),
                             by_task=dict(tasks), unique_parents=len(keys[split]["parent_source_id"]))
    for split, path in inputs.items():
        if hashlib.sha256(path.read_bytes()).hexdigest() != counts[split]["sha256"]:
            raise ValueError(f"{split} manifest changed during read; repeat on a stable pair")
    overlaps = {name: len(keys["train"][name].keys() & keys["val"][name].keys()) for name in keys["train"]}
    duplicates = {s: {name: sum(n - 1 for n in keys[s][name].values()) for name in UNIQUE} for s in inputs}
    passed = not (manifest_errors or any(overlaps.values()) or any(any(group.values()) for group in duplicates.values()))
    parents = keys["train"]["parent_source_id"].keys() | keys["val"]["parent_source_id"].keys()
    return {
        "schema": SCHEMA,
        "manifests": counts,
        "rows": sum(stats["count"] for stats in counts.values()),
        "unique_tasks": len(owners),
        "unique_parents": len(parents),
        "cross_split_shared_ids": overlaps,
        "within_split_excess_rows": duplicates,
        "ownership_errors": manifest_errors,
        "manifest_checks_passed": passed,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("train", type=Path)
    parser.add_argument("val", type=Path)
    parser.add_argument("--compare", type=Path, metavar="AUDIT_JSON",
                        help="Compare manifest hashes, counts by task and family, and unique parents/tasks with an audit.")
    args = parser.parse_args()
    try:
        result = summarize(args.train, args.val)
        if args.compare:
            ref = json.loads(args.compare.read_bytes())
            mismatches = []
            for split, stats in result["manifests"].items():
                for key in ("sha256", "count", "by_family", "by_task"):
                    if stats[key] != ref["manifests"][split][key]:
                        mismatches.append(f"{split}.{key}")
            for key in ("rows", "unique_tasks", "unique_parents"):
                if result[key] != ref["metrics"][key]:
                    mismatches.append(key)
            result["reference_mismatches"] = mismatches
        print(json.dumps(result, indent=2, sort_keys=True))
        return int(not result["manifest_checks_passed"] or bool(result.get("reference_mismatches")))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        print(f"Cannot summarize manifests: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
