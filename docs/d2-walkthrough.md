# Worked example: moving the placement receptacle

This StoreLeftoversInBowl ep88 example is the handoff’s recommended archived cross-environment smoke test; use `--family D2`. Its latest recorded production D2 full is DeliverStraw ep33/E627. See [GPU handoff, evidence and execution blockers](gpu-handoff.md).

For the current task-admission, split, QA and label requirements, read the [generation pipeline](generation-pipeline.md) and [dated production status](production-status.md). This page reproduces a historical frozen example; its replay evidence does not qualify every task in the newer roster.

The frozen example uses **StoreLeftoversInBowl**, Composite Pretrain human, episode **88**, version directory **20250804**. The original demonstration is the nominal parent. In the disturbed rollout, the placement bowl changes pose at transition **190** while the robot is executing the official `place` stage of `PickPlaceCounterToCounter`. The recorded stage spans frames `[151, 275)`. The derived event window is `[182, 199)`, giving 17 frames and 16 transitions. The Verification model's eight-transition input is a separate sampling unit. See the [recorded plan](../provenance/readonly-analysis.json).

To choose a different environment or parent, start with [parent screening](select-parent.md). The example below uses its original frozen job.

## 1. Download and inspect the nominal parent

Install RoboCasa in its own environment and use its official downloader. The task filter can retrieve other splits, so resolve the **pretrain/human** registry entry and use only that path for this example. Check that it points to the pinned version above. If the upstream version differs, treat the result as a different source until its identity and bytes are verified. See the [official installation instructions](https://robocasa.ai/docs/introduction/installation.html) and [dataset guide](https://robocasa.ai/docs/build/html/datasets/using_datasets.html).

```sh
python -m robocasa.scripts.download_datasets --tasks StoreLeftoversInBowl
python - <<'PY'
from robocasa.utils.dataset_registry import get_ds_meta
print(get_ds_meta(task="StoreLeftoversInBowl", split="pretrain", source="human")["path"])
PY
```

To inspect the episode files, paste that LeRobot directory at the prompt below.

```sh
printf "Paste the RoboCasa LeRobot directory: "
IFS= read -r SOURCE
find "$SOURCE/data" -name episode_000088.parquet
find "$SOURCE/extras/episode_000088" -maxdepth 1 -type f
find "$SOURCE/videos" -path '*/observation.images.robot0_agentview_right/episode_000088.mp4'
```

## 2. Check the event window

Run the [README Quick Start](historical-rpcl-guide.md#quick-start) from the RPCL checkout. It prompts for the LeRobot directory, locates the episode Parquet, and checks the required annotation columns.

This checks temporal eligibility. For the pinned example, compare its result with the recorded stage and frame bounds above. It does not establish the receiving object's role, the feasibility of a replacement pose, or the rendered effect.

## 3. Construct and freeze the disturbance

The intended construction flow is to identify the receiver from the nominal placement, choose a candidate absolute pose for the bowl, and verify support, geometry, clearance and camera visibility. Replay the prefix continuously to confirm the candidate at the event under the same source state and action timing. Freeze the chosen mutation, source registry and catalog hashes, event-state hash, runtime files, resource budget and reviewed physical evidence before launching a full rollout. The full worker starts from the source initial state, replays the original actions, applies the mutation at the frozen transition and continues to episode end.

**Private input boundary.** The public download and this repository support the source inspection and annotation-based planning above. The exact reviewed pose, static and prefix receipts, source catalog, frozen Job, wrapper and matched runtime are supplied by the project archive. The repository has no verified archive-free command for selecting and certifying a new D2 pose. Do not substitute a made-up pose or generate a reviewed contract from a successful window check.

## 4. Replay and verify the frozen example

With authorized archive access, use the project-provided Linux amd64 EGL environment, the matched simulator packages, and the model snapshot. Mount source data, frozen jobs, contracts and wrapper inputs read-only under the container paths recorded in the jobs. Mount the model originals read-only and keep the generated model XML in the separate writable tree created by the launcher. The [environment versions](../integration/environment.json), [simulator file hashes](../provenance/simulator-python-sha256.json) and [Torch file hashes](../provenance/torch-files.sha256) identify the verified dependencies. The complete portable image archive is still pending.

On a Linux GPU host with the archived base image available locally, build and start the D2 runner:

```sh
DOCKER_BUILDKIT=0 docker build --network none \
  --build-arg BASE_IMAGE=rpcl-egl-archive:f84915ef \
  -t rpcl-egl:local -f integration/Dockerfile .
python3 integration/run_container.py replay-config.json --family D2
```

The JSON configuration has `image`, `gpu`, `output` and `readonly_mounts`. Use a fresh output directory. The keys in `readonly_mounts` are absolute paths inside the container, and the values are host paths. The launcher accepts relative host paths and resolves them from the directory where you run it. Keep the container paths recorded in the frozen jobs so their path and hash checks still pass. For a single family, mount its archive tree at the corresponding frozen destination, for example `/data/rpcl/newest_disturbance_data/D2`, plus any separate receipt paths named by its Job. Include `/model-input`, `/wrapper-hashes.json`, the selected official source data and job tree, the matched Torch package directories and the checkout runtime as `/workspace/data_construction`. The [launcher](../integration/run_container.py) creates the writable output and model directories. With `--family D2`, provide just the D2 archive tree and a wrapper checksum JSON with a `D2` key. The [container entry point](../integration/direct_run.sh) prepares only D2 and invokes `rpcl-run queue`.

The D2 result should reach `PENDING_ARCHIVE`. The ledger should contain rollout, telemetry, window, video and pending archive stages. Use the actual full path from the run to repeat the structural check in the analysis environment:

```sh
rpcl-validate-full --evidence-only "$FULL"
```

A passing result verifies the recorded full structure and alignment. Check the journal, intervention evidence and video before human QA. Physical impact, visible onset, failure and training eligibility remain separate review decisions. The [one-pass verification record](../provenance/fresh-ledger-queue.json) contains the observed D2 artifact hashes for the recorded run.
