# RPCL Disturbance Data Construction Pipeline

## Table of Contents

- [Overview](#overview)
- [Project Structure](#project-structure)
- [What You Can Reproduce](#what-you-can-reproduce)
- [Installation and Quick Start](#installation-and-quick-start)
- [Worked D2 Example](docs/d2-walkthrough.md)

## Overview

RPCL studies when a robot should verify its execution. This repository constructs controlled physical disturbances in RoboCasa so researchers can compare a disturbed rollout with its nominal parent demonstration. For example, moving the bowl during a placement changes where the robot needs to place the object. A paired comparison helps evaluate whether the Verification Head responds to that change and how often it triggers during normal execution.

The source is official RoboCasa Composite Pretrain human demonstrations. Keep all variants of the same parent in the same split. The pipeline retains complete trajectories, intervention records, and derived event windows for review. Intervention time, visible onset, task failure, and Verification labels require distinct evidence. Legacy positive intervals and UNKNOWN values should not be used as onset ground truth.

| Family | What changes | Eligible stage | Verified example |
| --- | --- | --- | --- |
| D1 | The object the robot is about to grasp | Pick, before certified first contact | KettleBoiling, episode 60 |
| D2 | The receptacle or reference object for the current placement | Place | StoreLeftoversInBowl, episode 88 |
| D3 | An independent obstacle near the task workspace | Place | SteamInMicrowave, episode 20 |
| D4 | A task prerequisite, such as the state of a cabinet door | Pick or place, subject to a task-specific contract | StackBowlsCabinet, episode 30 |

See the [family policy](runtime/rpcl_v2_policy.json) and the [worked D2 example](docs/d2-walkthrough.md).

## Project Structure

```text
rpcl-disturbance-data-construction-pipeline/
├── README.md                          # Start here for scope, setup, and reproduction
├── docs/
│   └── d2-walkthrough.md              # Official demo to candidate planning, replay, and validation
├── runtime/
│   ├── rpcl_generation_v2.py          # Source checks and event-window planning
│   ├── rpcl_v2_policy.json             # Disturbance families and their eligible stages
│   ├── rpcl_run.py                    # Entry point for rpcl-run check, full, and queue
│   ├── rpcl_batch_orchestrator.py      # SQLite ledger, worker launch, and artifact stages
│   └── rpcl_validate_full.py          # Read-only validator for complete HDF5 rollouts
├── integration/
│   ├── Dockerfile                     # Builds from the matched Linux EGL base image
│   ├── environment.json              # Recorded simulator and package versions
│   ├── prepare_queue.py              # Prepares inputs from the four frozen jobs
│   ├── launch_wrapper.py             # Runs the selected family wrapper
│   └── run_container.py              # Sets up mounts and starts the isolated container
├── frozen/                           # Archived family-specific source variants
├── provenance/                       # Runtime hashes, receipts, and validation results
├── analysis_tests/                    # HDF5 validation and ledger fixtures
└── pyproject.toml                    # Python dependencies and CLI entry points
```

Start with the D2 walkthrough to inspect a nominal demonstration and plan an event window. The `integration/` scripts handle frozen-job replay when the required private inputs and simulator are available. See the [worked D2 example](docs/d2-walkthrough.md).

## What You Can Reproduce

| Starting inputs | Runnable work |
| --- | --- |
| Official RoboCasa data | Locate the nominal episode, inspect its source media, and check the annotated event window with the repository's planner when the required annotation columns are available. |
| An RPCL full HDF5 | Run the structural validator independently of the simulator. |
| Official data plus the private RPCL inputs and matched Linux EGL environment | Prepare and run the frozen jobs, validate full rollouts, and produce telemetry, event windows, video, and a pending review manifest. |

A fresh checkout and empty ledger completed all four frozen jobs in one pass on the matched Linux EGL environment. The result covers approved example replay and artifact processing through `PENDING_ARCHIVE`. Automatic candidate certification from a newly downloaded demonstration and installation using only public inputs remain open. See the [empty-ledger verification](provenance/fresh-ledger-queue.json).

## Installation and Quick Start

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[runner]'
python -m unittest discover -s analysis_tests
rpcl-validate-full --help
```

Read the [D2 walkthrough](docs/d2-walkthrough.md) for acquisition, construction, verification, and the private inputs required for the complete run. This repository is currently an internal archive. Any future public release needs a separate decision about which assets and evidence can be shared.
