# Screen environments and parent demonstrations

The later [handoff](gpu-handoff.md#current-roster-versus-historical-examples) reports task-unique family assignment constraints. Resolve the current assignment and split before promoting a screened parent; the historical proposed roster is not sufficient.

Before screening a new task, check the [current task/family admission workflow](generation-pipeline.md#2-admit-a-taskfamily-pair). The November 20 proposed roster includes tasks outside the internal Pretrain24 pool. Official source membership and annotation structure must be checked for each episode; a task name in a roster is insufficient.

Start with the official Composite Pretrain human registry entry for a task that exercises the intended family. Use Pretrain for disturbance construction and keep Target separate. The worked examples reproduce frozen jobs. Screening another parent starts a new candidate and requires its own evidence.

From the RPCL checkout, activate the analysis environment and paste the task's LeRobot root. This inventory prints the environment IDs and lists contiguous eligible stages long enough for the default event window. The IDs are properties of the source episode. Use the published split assignment before selecting a candidate, and keep derivatives of each parent together.

```sh
. .venv/bin/activate
printf "Paste the RoboCasa LeRobot directory: "
IFS= read -r SOURCE
python - "$SOURCE" D3 <<'PYCODE'
import csv
import json
import sys
from itertools import groupby
from pathlib import Path

import pandas as pd
from rpcl_generation_v2 import FAMILIES, annotations

root, family = Path(sys.argv[1]), sys.argv[2]
allowed = next(stages for code, stages in FAMILIES.values() if code == family)
columns = [
    "annotation.human.subtask_stage",
    "annotation.human.subtask_name",
    "subtask_idx",
]
writer = csv.writer(sys.stdout)
writer.writerow(["episode", "layout_id", "style_id", "start", "end_exclusive", "stage", "subtask"])
for parquet in sorted((root / "data").rglob("episode_*.parquet")):
    meta_path = root / "extras" / parquet.stem / "ep_meta.json"
    if not meta_path.is_file():
        print(f"Missing metadata: {parquet.stem}", file=sys.stderr)
        continue
    meta = json.loads(meta_path.read_text())
    stages, names, subtasks = annotations(root, pd.read_parquet(parquet, columns=columns))
    start = 0
    for (subtask, name, stage), run in groupby(zip(subtasks, names, stages)):
        end = start + sum(1 for _ in run)
        if int(subtask) >= 0 and stage in allowed and end - start >= 17 and str(name).strip():
            writer.writerow([parquet.stem, meta["layout_id"], meta["style_id"], start, end, stage, name])
        start = end
PYCODE
```

Replace `D3` with the desired family. An eligible span `[start, end)` can contain an event only when `start + 8 <= event <= end - 9` for the default window. Use layout and style to screen candidate environments, then inspect the intended object roles in the nominal video and simulation state. For D1, locate certified first target-gripper contact and apply the approved lead margin. For D2, confirm the receiving object and support geometry. For D3, verify the obstacle's role and workspace relationship. For D4, identify the task-specific prerequisite and its approved predicate. Keep source identity, selected event, mutation, and reviewed evidence together in a new frozen job. The inventory performs temporal screening only.
