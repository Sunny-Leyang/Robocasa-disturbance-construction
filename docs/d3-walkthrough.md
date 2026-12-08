# Worked example for D3

The handoff identifies SteamInMicrowave as a legacy replay example outside the current training plan. Its latest recorded D3 full is GatherCuttingTools ep38/E604; the two newer PlaceFoodInBowls exports remain Static-only. See [GPU handoff, evidence and execution blockers](gpu-handoff.md).

For the current task-admission, split, QA and label requirements, read the [generation pipeline](generation-pipeline.md) and [dated production status](production-status.md). This page reproduces a historical frozen example; its replay evidence does not qualify every task in the newer roster.

Move an independent obstacle near the active placement workspace. Any later contact requires separate evidence. The frozen example uses **SteamInMicrowave**, Composite Pretrain human episode **20** at transition **208**.

To choose a different environment or parent, start with [parent screening](select-parent.md). The example below uses its original frozen job.

## 1. Download the official parent

Run in the RoboCasa environment. Use the printed Pretrain human path for the next step. The task filter may download other splits. See the [RoboCasa dataset guide](https://robocasa.ai/docs/build/html/datasets/using_datasets.html).

```sh
python -m robocasa.scripts.download_datasets --tasks SteamInMicrowave
python - <<'PYCODE'
from robocasa.utils.dataset_registry import get_ds_meta

print(get_ds_meta(task="SteamInMicrowave", split="pretrain", source="human")["path"])
PYCODE
```

The verified example uses dataset directory `20250714/lerobot`. For exact replay, match the source hashes in the frozen Job's source catalog.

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
matches = list((source / "data").rglob("episode_000020.parquet"))
if len(matches) != 1:
    raise SystemExit(f"Expected one episode Parquet, found {len(matches)}")
rows = pd.read_parquet(matches[0])
required = {
    "episode_index", "subtask_idx",
    "annotation.human.subtask_stage", "annotation.human.subtask_name",
}
if required - set(rows.columns):
    raise SystemExit(f"Missing annotation columns: {sorted(required - set(rows.columns))}")
if set(rows["episode_index"]) != {20}:
    raise SystemExit("Unexpected episode identity")

stages, names, subtasks = annotations(source, rows)
event = 208
print(json.dumps(plan_candidate("path_or_workspace_obstruction", stages, names, subtasks, event), indent=2))
PYCODE
```

Expect the `place` stage and frame interval `[200, 217)` when the pinned source has the required annotations and passes the check. Compare the returned stage and subtask bounds with the [recorded plan](../provenance/readonly-analysis.json).

## 3. Replay and verify the full

Private inputs start at physical candidate certification. Obtain the frozen obstacle pose, task-critical object identities, geometry and support evidence, static and prefix receipts, and the matched mesh adapter.

The archive case is `D3/SteamInMicrowave_ep000020_event0208`. Use its `full_v1/job.json` and `prefix_code_v1/observe_worker.py`, together with the pinned source catalog, runtime and model assets. For the read-only mount configuration and EGL build commands, follow the [shared container setup in the D2 guide](d2-walkthrough.md#4-replay-and-verify-the-frozen-example).

Use the shared container setup with this family's archive tree and a wrapper checksum JSON containing `D3`. From the host checkout, choose a fresh output directory in the config and run:

```sh
python3 integration/run_container.py replay-config.json --family D3
```

The launcher prepares only D3 and runs it through SQLite.

Expect `PENDING_ARCHIVE` and five ledger stages covering the full rollout, telemetry, event window, video and pending review manifest. Set `FULL` to the complete rollout's HDF5 path from the ledger, then check its structure and alignment.

```sh
rpcl-validate-full --evidence-only "$FULL"
```

Human QA and training-label eligibility are separate review decisions. See the [recorded one-pass queue result](../provenance/fresh-ledger-queue.json).
