# Worked example for D1

Move the object the robot is about to grasp. The frozen event precedes certified first gripper contact. The frozen example uses **KettleBoiling**, Composite Pretrain human episode **60** at transition **177**.

## 1. Download the official parent

Run in the RoboCasa environment. Use the printed Pretrain human path for the next step. The task filter may download other splits. See the [RoboCasa dataset guide](https://robocasa.ai/docs/build/html/datasets/using_datasets.html).

```sh
python -m robocasa.scripts.download_datasets --tasks KettleBoiling
python - <<'PYCODE'
from robocasa.utils.dataset_registry import get_ds_meta

print(get_ds_meta(task="KettleBoiling", split="pretrain", source="human")["path"])
PYCODE
```

The verified example uses dataset directory `20250725/lerobot`. For exact replay, match the source hashes in the frozen Job's source catalog.

## 2. Check the event window

From the RPCL checkout, activate the analysis environment from [Installation](../README.md#installation). At the prompt, paste the printed LeRobot path or a path relative to the checkout. This step requires the episode Parquet annotations and the task vocabulary in `meta/tasks.jsonl`.

```sh
. .venv/bin/activate
printf "Paste the RoboCasa LeRobot directory: "
IFS= read -r SOURCE
python - "$SOURCE" <<'PYCODE'
import json
import sys
from pathlib import Path

import pandas as pd
from rpcl_generation_v2 import annotations, subtask_span

source = Path(sys.argv[1])
matches = list((source / "data").rglob("episode_000060.parquet"))
if len(matches) != 1:
    raise SystemExit(f"Expected one episode Parquet, found {len(matches)}")
rows = pd.read_parquet(matches[0])
required = {
    "episode_index", "subtask_idx",
    "annotation.human.subtask_stage", "annotation.human.subtask_name",
}
if required - set(rows.columns):
    raise SystemExit(f"Missing annotation columns: {sorted(required - set(rows.columns))}")
if set(rows["episode_index"]) != {60}:
    raise SystemExit("Unexpected episode identity")

stages, names, subtasks = annotations(source, rows)
event = 177
start, end = subtask_span(stages, names, subtasks, event)
if stages[event] != "pick" or not start <= event - 8 < event + 9 <= end:
    raise SystemExit("D1 window is outside the eligible pick span")
print(json.dumps({"event_transition": event, "stage": stages[event],
                  "frame_start": event - 8, "frame_end_exclusive": event + 9}, indent=2))
PYCODE
```

Expect the `pick` stage and frame interval `[169, 186)` when the pinned source has the required annotations and passes the check. The offline check expresses the D1 temporal bounds only.

## 3. Replay and verify the full

The private archive is required at the native-contact gate. Use the certificate referenced by the frozen Job, which binds the target, first contact, lead margin and source event state. The public-data check above establishes only the stage and temporal bounds.

The archive case is `D1/KettleBoiling_ep000060_event0177`. Use its `full_v5/job.json` and `prefix_code_v5/observe_worker.py`, together with the pinned source catalog, runtime and model assets. For the read-only mount configuration and EGL build commands, follow the [shared container setup in the D2 guide](d2-walkthrough.md#4-replay-and-verify-the-frozen-example).

The shared launcher prepares all four configs. Preparing the configs requires the complete four-family archive, even for the single-family command below. In a provisioned container, run the preparation commands from the [container entry point](../integration/direct_run.sh) through `prepare_queue.py` before using that command. The shipped container starts with `RUN_ROOT=/isolated`. This is the container-side output mount. On the host, choose its location with the launcher configuration’s `output` field. The generated configs live under `$RUN_ROOT/jobs`. Pass this family's Job to the queue. Run with a fresh output root for a new attempt.

```sh
RUN_ROOT=/isolated
rpcl-run queue --ledger "$RUN_ROOT/ledger" \
  --trusted-contracts "$RUN_ROOT/jobs/trusted.json" \
  --launchers "$RUN_ROOT/jobs/launchers.json" \
  "$RUN_ROOT/jobs/D1.json"
```

Expect `PENDING_ARCHIVE` and five ledger stages covering the full rollout, telemetry, event window, video and pending review manifest. Set `FULL` to the complete rollout's HDF5 path from the ledger, then check its structure and alignment.

```sh
rpcl-validate-full --evidence-only "$FULL"
```

Human QA and training-label eligibility are separate review decisions. See the [recorded one-pass queue result](../provenance/fresh-ledger-queue.json).
