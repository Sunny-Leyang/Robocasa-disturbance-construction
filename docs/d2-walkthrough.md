# Worked example: moving the placement receptacle

The frozen example uses **StoreLeftoversInBowl**, Composite Pretrain human, episode **88**, version directory **20250804**. The original demonstration is the nominal parent. In the disturbed rollout, the placement bowl changes pose at transition **190** while the robot is executing the official `place` stage of `PickPlaceCounterToCounter`. The recorded stage spans frames `[151, 275)`. The derived event window is `[182, 199)`, giving 17 frames and 16 transitions. The Verification model's eight-transition input is a separate sampling unit. See the [recorded plan](../provenance/readonly-analysis.json).

## 1. Download and inspect the nominal parent

Install RoboCasa in its own environment and use its official downloader. The task filter can retrieve other splits, so resolve the **pretrain/human** registry entry and use only that path for this example. Check that it points to the pinned version above. If the upstream version differs, treat the result as a different source until its identity and bytes are verified. See the [official installation instructions](https://robocasa.ai/docs/introduction/installation.html) and [dataset guide](https://robocasa.ai/docs/build/html/datasets/using_datasets.html).

```sh
python -m robocasa.scripts.download_datasets --tasks StoreLeftoversInBowl
python - <<'PY'
from robocasa.utils.dataset_registry import get_ds_meta
print(get_ds_meta(task="StoreLeftoversInBowl", split="pretrain", source="human")["path"])
PY
```

Set `SOURCE` to that LeRobot directory. Locate the episode data, replay inputs and camera video.

```sh
find "$SOURCE/data" -name episode_000088.parquet
find "$SOURCE/extras/episode_000088" -maxdepth 1 -type f
find "$SOURCE/videos" -path '*/observation.images.robot0_agentview_right/episode_000088.mp4'
```

## 2. Check the event window

Run this from the RPCL checkout with the analysis environment active. Set `PARQUET` to the exact episode file above. The repository reads the official vocabulary in `meta/tasks.jsonl` and checks the stage and window boundaries. The command requires subtask annotations in the stated columns. If they are missing, stop at source inspection until a compatible annotation export is available.

```sh
python - "$SOURCE" "$PARQUET" <<'PY'
import json
import sys
import pandas as pd
from rpcl_generation_v2 import annotations, plan_candidate

root, parquet = sys.argv[1:]
rows = pd.read_parquet(parquet)
if set(rows["episode_index"]) != {88}:
    raise SystemExit("Expected episode 88")
stages, names, subtasks = annotations(root, rows)
plan = plan_candidate("reference_or_receptacle_changed", stages, names, subtasks, 190)
print(json.dumps(plan, indent=2))
PY
```

This checks temporal eligibility. For the pinned example, compare its result with the recorded stage and frame bounds above. It does not establish the receiving object's role, the feasibility of a replacement pose, or the rendered effect.

## 3. Construct and freeze the disturbance

The intended construction flow is to identify the receiver from the nominal placement, choose a candidate absolute pose for the bowl, and verify support, geometry, clearance and camera visibility. Replay the prefix continuously to confirm the candidate at the event under the same source state and action timing. Freeze the chosen mutation, source registry and catalog hashes, event-state hash, runtime files, resource budget and reviewed physical evidence before launching a full rollout. The full worker starts from the source initial state, replays the original actions, applies the mutation at the frozen transition and continues to episode end.

**Private input boundary.** The public download and this repository support the source inspection and annotation-based planning above. The exact reviewed pose, static and prefix receipts, source catalog, frozen Job, wrapper and matched runtime are supplied by the project archive. The repository has no verified archive-free command for selecting and certifying a new D2 pose. Do not substitute a made-up pose or generate a reviewed contract from a successful window check.

## 4. Replay and verify the frozen example

With authorized archive access, use the project-provided Linux amd64 EGL environment, the matched simulator packages, and the model snapshot. Mount source data, frozen jobs, contracts and wrapper inputs read-only under the container paths recorded in the jobs. Mount the model originals read-only and keep the generated model XML in the separate writable tree created by the launcher. The [environment versions](../integration/environment.json), [simulator file hashes](../provenance/simulator-python-sha256.json) and [Torch file hashes](../provenance/torch-files.sha256) identify the verified dependencies. The complete portable image archive is still pending.

On a Linux GPU host with the archived base image available locally, build and start the four-example runner:

```sh
DOCKER_BUILDKIT=0 docker build --network none \
  --build-arg BASE_IMAGE=rpcl-egl-archive:f84915ef \
  -t rpcl-egl:local -f integration/Dockerfile .
python3 integration/run_container.py replay-config.json
```

The JSON configuration has `image`, `gpu`, `output` and `readonly_mounts`. Use a fresh output directory. The keys in `readonly_mounts` are absolute paths inside the container, and the values are host paths. The launcher accepts relative host paths and resolves them from the directory where you run it. Keep the container paths recorded in the frozen jobs so their path and hash checks still pass. Include `/model-input`, `/wrapper-hashes.json`, the archived source data and job trees, the matched Torch package directories and the checkout runtime as `/workspace/data_construction`. The [launcher](../integration/run_container.py) creates the writable output and model directories. The [container entry point](../integration/direct_run.sh) prepares the four jobs and invokes `rpcl-run queue`. To run only D2 in an already provisioned environment after preparing jobs, pass only `D2.json` to that queue command.

The D2 result should reach `PENDING_ARCHIVE`. The ledger should contain rollout, telemetry, window, video and pending archive stages. Use the actual full path from the run to repeat the structural check in the analysis environment:

```sh
rpcl-validate-full --evidence-only "$FULL"
```

A passing result verifies the recorded full structure and alignment. Check the journal, intervention evidence and video before human QA. Physical impact, visible onset, failure and training eligibility remain separate review decisions. The [one-pass verification record](../provenance/fresh-ledger-queue.json) contains the observed D2 artifact hashes for the recorded run.
