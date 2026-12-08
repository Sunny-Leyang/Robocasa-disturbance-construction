# RoboCasa Disturbance Generation

EVERT injects one external change into a RoboCasa manipulation demonstration. It restores the scene before the intervention and replays the recorded actions. A synchronized, unmodified replay around the event reveals when the change first becomes visible in the right or wrist camera. The paired observations and onset labels can train or evaluate a visual disturbance detector.

## Table of Contents

[Disturbance Families](#disturbance-families) · [Project Structure](#project-structure) · [Installation](#installation) · [Download Data and Assets](#download-data-and-assets) · [Quick Start](#quick-start) · [Outputs](#outputs)

## Disturbance Families

| Family | What the intervention changes | How the generator selects it |
| --- | --- | --- |
| [D1 · Grasp target](evert/evert_disturbance_v2/interventions/d1_grasp_target.py) | Moves the object the robot is reaching for horizontally before grasp. | During a Pick subtask, find the first recorded gripper–object contact, identify the contacted object and select an earlier frame. |
| [D2 · Placement receiver](evert/evert_disturbance_v2/interventions/d2_receiver.py) | Shifts the movable receptacle that should receive the carried object. The robot continues toward its recorded release position. | During Place, locate the intended release destination and select an unambiguous receptacle nearby, excluding the carried object. |
| [D3 · Workspace obstacle](evert/evert_disturbance_v2/interventions/d3_obstacle.py) | Relocates a separate scene object onto a supporting surface near the gripper's upcoming path. | During Place, identify the carried object, select a distinct distractor and use its collision geometry and the support height to propose a new pose. |
| [D4 · Access door](evert/evert_disturbance_v2/interventions/d4_door.py) | Partially closes an open cabinet or appliance door across an upcoming access path. | Identify the task-relevant fixture and hinge, check the door's sweep, and verify that the new angle obstructs the recorded robot or carried-object path. Later contact or task failure can be a consequence. |

All four families use the same replay, camera rendering and physical readback. The fused label marks the first visible change in either camera and its configured positive interval. Task success and physical recovery are separate outcomes. [Generation and label definitions](docs/evert-v2/method.md)

## Project Structure

| Path | Responsibility |
| --- | --- |
| [`scripts/generate.py`](scripts/generate.py) | List frozen intervention recipes and replay one by job ID. |
| [`evert/evert_disturbance_v2/interventions/`](evert/evert_disturbance_v2/interventions/) | Four family-specific modules select targets, events and changes, as linked above. |
| [`discovery.py`](evert/evert_disturbance_v2/discovery.py) and [`worker.py`](evert/evert_disturbance_v2/worker.py) | Search official demonstrations for candidates, then apply the selected change and replay the recorded actions. |
| [`physical_readback.py`](evert/evert_disturbance_v2/physical_readback.py) and [`admission.py`](evert/evert_disturbance_v2/admission.py) | Independently check the generated trajectory and publish accepted records to the correct split manifest. |
| [`tools/evert/`](tools/evert/) | Audit manifests and trajectories across a dataset. |

The [method](docs/evert-v2/method.md) describes the scientific checks. The [offline tests](.github/workflows/evert-reproducibility.yml), [archived replay helpers](runtime/) and [archived single-recipe instructions](examples/evert-v2/) are supporting material.

## Installation

```bash
git clone https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline.git
cd rpcl-disturbance-data-construction-pipeline
git rev-parse HEAD
python3 scripts/generate.py --help
```

Listing and preparing recipes requires Python 3.11+. For a physical replay, use an authorized rendering GPU and install the matching Linux RoboCasa/robosuite environment with MuJoCo, EGL and ffprobe. The replay engine, native control-cadence helper, gripper initializer and hybrid trajectory loader must be available at the paths expected by the selected release. [RoboCasa installation](https://robocasa.ai/docs/build/html/introduction/installation.html) · [Replay dependencies](evert/README.md#reproduce-a-physical-sample)

## Download Data and Assets

Run the official downloaders in the RoboCasa environment to install all kitchen assets and demonstration datasets. EVERT uses the **Composite Pretrain human** demonstrations in that collection.

```bash
python -m robocasa.scripts.setup_macros
python -m robocasa.scripts.download_kitchen_assets
python -m robocasa.scripts.download_datasets --all
```

Obtain the matching EVERT release inputs separately. Set `EVERT_INPUTS` to the directory containing `CONFIG.json`, `QUEUE.json` and `TASK_SPLIT.json`. Each recipe identifies its official source episode, files and hashes. [Official dataset download guide](https://robocasa.ai/docs/build/html/datasets/using_datasets.html)

## Quick Start

List the recipes, select a job ID from the last column, then replay it. Run these commands in Bash from the repository root.

```bash
export EVERT_INPUTS=/path/to/evert-release-inputs
python3 scripts/generate.py --inputs "$EVERT_INPUTS" --list
read -r -p 'Job ID: ' JOB_ID
python3 scripts/generate.py --inputs "$EVERT_INPUTS" --job "$JOB_ID" --out-root outputs --through validate
```

`validate` checks nominal continuity and geometry, renders the disturbed trajectory, runs independent physical readback and verifies the split manifest entry. Look for `verified_manifest_row` in the result. For a partial run, select `--through setup` to verify the recipe inputs or `--through check` for the CPU replay checks. Use a fresh output root when repeating the same job. To select a new event from an annotated demonstration, see [candidate discovery](docs/evert-v2/method.md#discover-a-new-intervention).

## Outputs

```text
outputs/
└── <task>/
    └── <job-id>/
        ├── episode.hdf5            # Simulated RGB suffix, state, actions and labels
        ├── RESULT.json             # Generation result and artifact identity
        ├── PHYSICAL_READBACK.json  # Independent check of the generated trajectory
        ├── train_manifest.json     # Training records admitted for this run
        └── val_manifest.json       # Validation records admitted for this run
```

After validation, the five names link to artifacts in the run's `.replay/` directory. The manifests record absolute artifact paths, so keep the job directory at its recorded path for verification. A job contributes one row to its assigned split. To reconstruct the complete camera sequence, read the official video before the branch point and the HDF5 RGB suffix from that point onward. [Trajectory format](docs/evert-v2/method.md#read-the-example-as-a-hybrid-trajectory)
