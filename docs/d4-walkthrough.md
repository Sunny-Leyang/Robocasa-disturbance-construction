# Worked example for D4

The handoff reports StackBowlsCabinet as uniquely assigned to D4 under the later task plan. Its latest recorded D4 full is DryDrinkware ep51/E192, which uses a dedicated wrapper and publication adapter rather than this example’s generic queue path. See [GPU handoff, evidence and execution blockers](gpu-handoff.md).

For the current task-admission, split, QA and label requirements, read the [generation pipeline](generation-pipeline.md) and [dated production status](production-status.md). This page reproduces a historical frozen example; its replay evidence does not qualify every task in the newer roster.

Change the state of the task-related cabinet door during placement. The frozen example uses **StackBowlsCabinet**, Composite Pretrain human episode **30** at transition **591**.

To choose a different environment or parent, start with [parent screening](select-parent.md). The example below uses its original frozen job.

## 1. Download the official parent

Run in the RoboCasa environment. Use the printed Pretrain human path for the next step. The task filter may download other splits. See the [RoboCasa dataset guide](https://robocasa.ai/docs/build/html/datasets/using_datasets.html).

```sh
python -m robocasa.scripts.download_datasets --tasks StackBowlsCabinet
python - <<'PYCODE'
from robocasa.utils.dataset_registry import get_ds_meta

print(get_ds_meta(task="StackBowlsCabinet", split="pretrain", source="human")["path"])
PYCODE
```

The verified example uses dataset directory `20250717/lerobot`. For exact replay, match the source hashes in the frozen Job's source catalog.

## 2. Check the event window

From the RPCL checkout, activate the analysis environment from [Installation](historical-rpcl-guide.md#installation). At the prompt, paste the printed LeRobot path or a path relative to the checkout. This step requires the episode Parquet annotations and the task vocabulary in `meta/tasks.jsonl`.

```sh
. .venv/bin/activate
printf "Paste the RoboCasa LeRobot directory: "
IFS= read -r SOURCE
python - "$SOURCE" <<'PYCODE'
import json
import sys
from pathlib import Path

import pandas as pd
from rpcl_generation_v2 import annotations, plan_candidate

source = Path(sys.argv[1])
matches = list((source / "data").rglob("episode_000030.parquet"))
if len(matches) != 1:
    raise SystemExit(f"Expected one episode Parquet, found {len(matches)}")
rows = pd.read_parquet(matches[0])
required = {
    "episode_index", "subtask_idx",
    "annotation.human.subtask_stage", "annotation.human.subtask_name",
}
if required - set(rows.columns):
    raise SystemExit(f"Missing annotation columns: {sorted(required - set(rows.columns))}")
if set(rows["episode_index"]) != {30}:
    raise SystemExit("Unexpected episode identity")

stages, names, subtasks = annotations(source, rows)
event = 591
print(json.dumps(plan_candidate("task_precondition_violated", stages, names, subtasks, event), indent=2))
PYCODE
```

Expect the `place` stage and frame interval `[583, 600)` when the pinned source has the required annotations and passes the check. Compare the returned stage and subtask bounds with the [recorded plan](../provenance/readonly-analysis.json).

## 3. Replay and verify the full

Private inputs start at task-aware physical certification. Obtain the frozen access-joint mutation, sweep and online gate evidence, and the original v12 fidelity, local ROI and execution authorization files through read-only mounts. See the [technical contract summary](../provenance/d4-contract-technical.json).

The archive case is `D4/StackBowlsCabinet_ep000030_event0591`. Use its `full_v12/job.json` and `taskaware_code_v12/observe_worker.py`, together with the pinned source catalog, runtime and model assets. For the read-only mount configuration and EGL build commands, follow the [shared container setup in the D2 guide](d2-walkthrough.md#4-replay-and-verify-the-frozen-example).

Also mount the D4 source-validation receipt `source_policy_v1/D4_ep30.source_validation_v3.json` at its frozen path under the archive root. This receipt sits beside the D4 directory in the original archive.

Use the shared container setup with this family's archive tree and a wrapper checksum JSON containing `D4`. From the host checkout, choose a fresh output directory in the config and run:

```sh
python3 integration/run_container.py replay-config.json --family D4
```

The launcher prepares only D4 and runs it through SQLite.

Expect `PENDING_ARCHIVE` and five ledger stages covering the full rollout, telemetry, event window, video and pending review manifest. Set `FULL` to the complete rollout's HDF5 path from the ledger, then check its structure and alignment.

```sh
rpcl-validate-full --evidence-only "$FULL"
```

Human QA and training-label eligibility are separate review decisions. See the [recorded one-pass queue result](../provenance/fresh-ledger-queue.json).
