# Historical RPCL generation and analysis guide

This guide describes the earlier RPCL implementation. The [project home](../README.md) describes EVERT v2. Run commands below from the repository root.

Current Stage B development status is maintained in [PROGRESS.md](../PROGRESS.md), with [engineering changes](../CHANGELOG.md) and the [private development/deployment workflow](../docs/development-workflow.md). This branch imports sanitized engineering history and preserves the existing release branch. Historical production snapshots below retain their original dates; consult PROGRESS for the latest verified observation. The [Source-State Branch continuation](../docs/source-state-branch.md) records experimental seam safeguards and the isolated GPU-access result; neither constitutes a new full.

## Table of Contents

- [Overview](#overview)
- [Current Generation Workflow](#current-generation-workflow)
- [External GPU Handoff](../docs/gpu-handoff.md)
- [Worked Examples](#worked-examples)
- [Screen Environments and Parents](../docs/select-parent.md)
- [Project Structure](#project-structure)
- [Production Status](../docs/production-status.md)
- [What You Can Reproduce](#what-you-can-reproduce)
- [Installation](#installation)
- [Download Datasets](#download-datasets)
- [Quick Start](#quick-start)
- [Usage](#usage)

## Overview

RPCL studies when a robot should verify its execution. This repository builds paired examples for that question. Each pair starts from an official RoboCasa Composite Pretrain human demonstration. The nominal parent shows normal execution. In the disturbed rollout, the simulator changes one task-relevant part of the scene at a selected transition and continues replaying the recorded actions. In this pipeline, Disturbance is defined as a task-relevant external environmental change that is not explained by the robot's current embodied state and executed action.

The pipeline retains the full trajectory, action and state records, intervention evidence, and a derived event window. The event transition records when the simulator applies the intervention. When the effect first becomes visible and whether the task fails require separate evidence. Keep all variants of the same parent in the same data split. Human QA and training-label eligibility are tracked separately.

### Why these four families?

Stage B groups disturbances by the role that changes during execution. Moving and removing the active grasp target both change the robot's direct target (D1). Moving a bowl while carrying an object changes the destination (D2). Moving a separate object into the workspace affects access or clearance (D3). Changing a cabinet door can invalidate a condition needed for the current task (D4). The affected role guides what to inspect in the nominal parent and which evidence to collect during replay.

FailCoT and ViFailback provide comparisons for failure diagnosis. In one audited FailCoT BridgeDataV2 execution pair, both records use the same images and differ in the spatial instruction. ViFailback's annotated trajectories show how failures can be localized to subtasks and keyframes. These comparisons motivate retaining both the intended task and evidence of what changed. RPCL's four family labels describe the injected scene change. Failure and correction can be assessed separately from that intervention. [FailCoT pair audit](https://github.com/Sunny-Leyang/VLM-failure-detection-notes/blob/main/failure%20dataset/FailCoT/FC-001_Execution_Pair_Provenance.md) · [ViFailback taxonomy audit](https://github.com/Sunny-Leyang/VLM-failure-detection-notes/blob/main/failure%20dataset/ViFailback/VF-002_Failure_Taxonomy.md)

## Current Generation Workflow

For a first reading, follow the [researcher pipeline guide](../docs/generation-pipeline.md): source and split → task/family admission → parent and event screening → physical candidate and continuous prefix → frozen job → genuine full → independent readback and deduplication → human QA and evidence-based labels. It explains what each step establishes and what inputs you need to proceed.

The latest read-only production snapshot, captured **November 20, 2026 (EST)**, reports **D1: 72, D2: 51, D3: 26, D4: 7** engineering fulls. All four families still have **zero label-eligible and zero dataset-accepted samples** in that monitor. Production is in **TASK_FIRST** mode with bulk dispatch disabled; the 2,400-full quota is a configured target, not a completed dataset or a command to launch. See [status and evidence](../docs/production-status.md).

The November 20 roster audit describes 26 active task/family pairs across 22 tasks, including proposed train and validation probes. A roster proposal, a task admitted by the runtime, and a validated sample are separate records. The [admission guide](../docs/generation-pipeline.md#2-admit-a-taskfamily-pair) explains this distinction and the current expansion beyond the internal Pretrain24 pool.

This checkout's tested generation interface replays the **four frozen examples below**, including one-family-only archive mounting. The newer production task-first dispatcher and admission audit remain private operational tooling; this update documents their requirements without claiming that `rpcl-run queue` implements them. Newly downloaded official data alone supports inspection and temporal screening; exact physical replay still needs the private inputs listed below.

### CPU discovery and external GPU handoff

The supplied November 20 handoff adds task-first CPU discovery and leased GPU stages. Read the [handoff guide](../docs/gpu-handoff.md) before using its metadata ZIP. Its two D3 PlaceFoodInBowls jobs (episodes 32 and 76) are **Static-only**, with unassigned splits and no Prefix/Full pass. Offline review found an incompatible coordinator index shape and two Job/model SHA binding mismatches in the supplied export; it is **not ready for direct execution**. The [offline audit command](../docs/gpu-handoff.md#inspect-the-supplied-metadata-without-executing-jobs) reproduces these findings without production access.

The handoff's latest successful engineering examples are D1 **LoadDishwasher ep54/E485**, D2 **DeliverStraw ep33/E627**, D3 **GatherCuttingTools ep38/E604** and D4 **DryDrinkware ep51/E192**. Their recorded hashes and execution boundaries are in the guide; this update did not rerun them. For an archived cross-environment smoke test, use the existing **D2 ep88** walkthrough with `--family D2`, after verifying the matched inputs and resources. KettleBoiling and SteamInMicrowave below remain historical replay examples outside the handoff's current training plan. StackBowlsCabinet has a reported task-unique D4 assignment, which needs reconciliation with the older proposed roster.

## Worked Examples

These are the original archived replay examples. For new task-first construction and latest successful cases, use the [handoff guide](../docs/gpu-handoff.md). Start with the RoboCasa download and event-window commands for your family. At the archive step, obtain the frozen job, reviewed evidence, wrapper, and matched Linux EGL runtime and model assets.

| Family and intervention | Verified example | Reproduction commands | Where private archive access starts |
| --- | --- | --- | --- |
| D1 moves the grasp target before certified first contact during pick. | KettleBoiling, episode 60, transition 177 | [Download](../docs/d1-walkthrough.md#1-download-the-official-parent) · [Check window](../docs/d1-walkthrough.md#2-check-the-event-window) · [Replay and validate](../docs/d1-walkthrough.md#3-replay-and-verify-the-full) | Native-contact certification. Obtain the certificate that binds the target, first contact, lead margin, and source state. |
| D2 moves the receptacle or reference object during place. | StoreLeftoversInBowl, episode 88, transition 190 | [Download](../docs/d2-walkthrough.md#1-download-and-inspect-the-nominal-parent) · [Check window](../docs/d2-walkthrough.md#2-check-the-event-window) · [Replay and validate](../docs/d2-walkthrough.md#4-replay-and-verify-the-frozen-example) | Pose approval and job freezing. Obtain the reviewed bowl pose and its static and prefix evidence. |
| D3 moves an independent obstacle near the placement workspace. | SteamInMicrowave, episode 20, transition 208 | [Download](../docs/d3-walkthrough.md#1-download-the-official-parent) · [Check window](../docs/d3-walkthrough.md#2-check-the-event-window) · [Replay and validate](../docs/d3-walkthrough.md#3-replay-and-verify-the-full) | Physical candidate certification. Obtain the frozen obstacle pose, geometry and support evidence, and matched mesh adapter. |
| D4 changes a task prerequisite during pick or place. The example changes a cabinet door during place. | StackBowlsCabinet, episode 30, transition 591 | [Download](../docs/d4-walkthrough.md#1-download-the-official-parent) · [Check window](../docs/d4-walkthrough.md#2-check-the-event-window) · [Replay and validate](../docs/d4-walkthrough.md#3-replay-and-verify-the-full) | Task-specific certification. Obtain the frozen door mutation, fidelity and local visibility contracts, and scoped execution authorization. |

D1–D4 come from the RPCL Stage B Head Data Construction research notes, sections 15 and 15.1. The taxonomy follows the affected entity’s role in the task. D1 includes changes such as moving, rotating, or removing the active manipulation target. D2 changes its goal, receptacle, or reference. D3 adds or changes an obstruction during execution. D4 violates a physical prerequisite of the task. The examples above use the narrower stage and evidence rules in the [frozen family policy](../runtime/rpcl_v2_policy.json).

## Project Structure

```text
rpcl-disturbance-data-construction-pipeline/
├── README.md                          # Start here for scope, setup, and reproduction
├── docs/
│   ├── gpu-handoff.md                 # CPU/GPU stage ownership, latest cases and export blockers
│   ├── generation-pipeline.md          # Task admission through full rollout and label review
│   ├── select-parent.md               # Screen official environments and temporal spans
│   ├── production-status.md           # Dated production counts and evidence limits
│   ├── d1-walkthrough.md              # Official demo to candidate planning, replay, and validation
│   ├── d2-walkthrough.md              # Official demo to candidate planning, replay, and validation
│   ├── d3-walkthrough.md              # Official demo to candidate planning, replay, and validation
│   └── d4-walkthrough.md              # Official demo to candidate planning, replay, and validation
├── runtime/
│   ├── rpcl_generation_v2.py          # Source checks and event-window planning
│   ├── rpcl_v2_policy.json            # Disturbance families and their eligible stages
│   ├── rpcl_run.py                    # Entry point for rpcl-run check, full, and queue
│   ├── rpcl_batch_orchestrator.py     # SQLite ledger, worker launch, and artifact stages
│   └── rpcl_validate_full.py          # Read-only validator for complete HDF5 rollouts
├── integration/
│   ├── Dockerfile                     # Builds from the matched Linux EGL base image
│   ├── environment.json               # Recorded simulator and package versions
│   ├── audit_handoff_metadata.py      # Offline ZIP integrity and manifest-binding checks
│   ├── prepare_queue.py               # Prepares inputs from the four frozen jobs
│   ├── launch_wrapper.py              # Runs the selected family wrapper
│   └── run_container.py               # Sets up mounts and starts the isolated container
├── frozen/                            # Archived family-specific source variants
├── provenance/                        # Runtime hashes, receipts, and validation results
├── analysis_tests/                    # HDF5 validation and ledger fixtures
└── pyproject.toml                     # Python dependencies and CLI entry points
```

Start with the D2 walkthrough to inspect a nominal demonstration and plan an event window. The `integration/` scripts handle frozen-job replay when the required private inputs and simulator are available. See the [worked D2 example](../docs/d2-walkthrough.md).

The [production status snapshot](../docs/production-status.md) records completed fulls, human QA, and dataset acceptance for all four families. Historical snapshots are retained.

## What You Can Reproduce

| Starting inputs | Runnable work |
| --- | --- |
| Official RoboCasa data | Locate the nominal episode, inspect its source media, and check the annotated event window with the repository's planner when the required annotation columns are available. |
| An RPCL full HDF5 | Run the structural validator independently of the simulator. |
| Official data plus the private RPCL inputs and matched Linux EGL environment | Prepare and run the frozen jobs, validate full rollouts, and produce telemetry, event windows, video, and a pending review manifest. |

A fresh checkout and empty ledger completed all four frozen jobs in one pass on the matched Linux EGL environment. The result covers approved example replay and artifact processing through `PENDING_ARCHIVE`. Automatic candidate certification from a newly downloaded demonstration and installation using only public inputs remain open. See the [empty-ledger verification](../provenance/fresh-ledger-queue.json).

## Installation

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[runner]'
python -m unittest discover -s analysis_tests
rpcl-validate-full --help
```

## Download Datasets

After installing [RoboCasa](https://robocasa.ai/docs/introduction/installation.html) in a separate environment, download **StoreLeftoversInBowl** and resolve its official **Composite Pretrain human** dataset path. The task filter can retrieve other splits as well. Use only the Pretrain human path printed by the registry. See the [official RoboCasa dataset guide](https://robocasa.ai/docs/build/html/datasets/using_datasets.html).

```sh
python -m robocasa.scripts.download_datasets --tasks StoreLeftoversInBowl
python - <<'PYCODE'
from robocasa.utils.dataset_registry import get_ds_meta

print(get_ds_meta(task="StoreLeftoversInBowl", split="pretrain", source="human")["path"])
PYCODE
```

The recorded example uses episode 88 from version directory `20250804`. A different version can change the annotations or timing. Use the matching version to compare against the recorded plan.

## Quick Start

From this checkout, activate the analysis environment created in [Installation](#installation). At the prompt, paste the LeRobot directory printed above. A path relative to the checkout also works. The command finds episode 88, checks the official annotations, and prints the D2 plan as JSON.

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
matches = list((source / "data").rglob("episode_000088.parquet"))
if len(matches) != 1:
    raise SystemExit(f"Expected one episode 88 parquet file, found {len(matches)}")

rows = pd.read_parquet(matches[0])
required = {
    "episode_index", "subtask_idx",
    "annotation.human.subtask_stage", "annotation.human.subtask_name",
}
missing = required - set(rows.columns)
if missing:
    raise SystemExit(f"Missing official annotation columns: {', '.join(sorted(missing))}")
if set(rows["episode_index"]) != {88}:
    raise SystemExit("Expected episode 88")

stages, names, subtasks = annotations(source, rows)
plan = plan_candidate("reference_or_receptacle_changed", stages, names, subtasks, 190)
print(json.dumps(plan, indent=2))
PYCODE
```

For the pinned example, expect transition `190`, stage `place`, subtask `PickPlaceCounterToCounter`, and event frames `[182, 199)`. The output checks temporal eligibility for this event. Physical pose approval and replay require further evidence. See the [recorded D2 plan](../provenance/readonly-analysis.json).

## Usage

| Task | Required inputs | Result |
| --- | --- | --- |
| Inspect the parent and check the D2 event window | Official episode Parquet and annotations, including the task vocabulary in `meta/tasks.jsonl` | A JSON plan with the event, official stage, and window bounds |
| Construct and freeze the exact D2 intervention | **Private archive access starts here** for the reviewed bowl pose, source catalog, static and prefix evidence, and frozen job | A reviewed job binding the source, mutation, contract, and execution budget |
| Replay the frozen job | Frozen inputs and wrapper, matching Linux EGL runtime and model assets | A full HDF5 rollout, execution journal, telemetry, event-window HDF5 and mapping, MP4, and a pending review manifest recorded in the SQLite ledger |
| Recheck an existing full | An RPCL full HDF5 and the analysis installation | A read-only structural check via `rpcl-validate-full --evidence-only "$FULL"` |

`PENDING_ARCHIVE` means the queue completed its engineering stages. Human QA and training-label eligibility are separate review decisions. The [worked D2 example](../docs/d2-walkthrough.md) explains how to prepare the private inputs and run the queue.

This repository is currently a private project archive. Any future public release requires a separate decision about which assets and evidence can be shared.
