# EVERT · RoboCasa Disturbance Generation

[![Offline regression tests](https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline/actions/workflows/evert-reproducibility.yml/badge.svg?branch=release%2Frpcl-analysis)](https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline/actions/workflows/evert-reproducibility.yml)

## Overview

EVERT builds training and evaluation data for **visual disturbance detection during robot manipulation**. It introduces one external change into an official RoboCasa demonstration and replays the robot's recorded actions. A separately simulated control shows what the right and wrist cameras would have seen over the same interval without the intervention. Their comparison identifies the first visible effect.

[Disturbance families](#disturbance-families) · [Generation pipeline](#generation-pipeline) · [Dataset](#dataset) · [Installation](#installation) · [Quick Start](#quick-start) · [Reproducibility](#reproducibility)

## Disturbance Families

Each panel shows four observations from a **single EVERT rollout**, slowed for inspection. The left image is the right-side camera and the right image is the wrist camera. The first observation is the last frame before injection. [Recording identities, frame indices and export provenance](assets/gallery/provenance.md)

<table>
<tr>
<td width="50%" valign="top"><a href="evert/evert_disturbance_v2/interventions/d1_grasp_target.py"><strong>D1 · Grasp target</strong></a><br/>
Move the target before the gripper's first contact. In <code>FreezeCookedFood</code>, the hot dog shifts 14 cm before the grasp.<br/>
<img src="assets/gallery/d1-grasp-target.gif" alt="Right and wrist views of the hot dog shifting before the gripper reaches it." width="410"/></td>
<td width="50%" valign="top"><a href="evert/evert_disturbance_v2/interventions/d2_receiver.py"><strong>D2 · Placement receiver</strong></a><br/>
Move the receptacle before the robot releases its object. In <code>PackIdenticalLunches</code>, the gray tray shifts 10 cm while the robot holds the fish.<br/>
<img src="assets/gallery/d2-placement-receiver.gif" alt="Right and wrist views of the receiving tray shifting under the held fish." width="410"/></td>
</tr>
<tr>
<td width="50%" valign="top"><a href="evert/evert_disturbance_v2/interventions/d3_obstacle.py"><strong>D3 · Workspace obstacle</strong></a><br/>
Move a separate object onto a support near the upcoming gripper path. In <code>SortingCleanup</code>, a pink object appears beside the held green vessel.<br/>
<img src="assets/gallery/d3-workspace-obstacle.gif" alt="The pink distractor enters the workspace beside the held vessel in the right and wrist views." width="410"/></td>
<td width="50%" valign="top"><a href="evert/evert_disturbance_v2/interventions/d4_door.py"><strong>D4 · Access door</strong></a><br/>
Partially close a task-relevant door across an upcoming access path. In <code>DryDrinkware</code>, the red cabinet door swings across the opening as the robot holds the cup.<br/>
<img src="assets/gallery/d4-access-door.gif" alt="The right view shows the cabinet door closing across the access path. The wrist view stays close to the cup." width="410"/></td>
</tr>
</table>

## Generation Pipeline

![EVERT pipeline showing the official prefix, simulated warm-up, full disturbed suffix, short nominal comparison, and independent readback before publication.](assets/pipeline.svg)

The worker restores the scene at frame `B` and warms both branches with recorded actions. It observes frame `E`, applies the intervention, then executes action `E`. The disturbed branch runs to the episode end. The nominal control runs through a short visibility probe. Within that probe, EVERT compares synchronized RGB observations over the target's segmentation masks and records the earliest visible change in either camera. This label measures visibility. Physical inconsistency and task success require separate evidence. [Method and label definitions](docs/evert-v2/method.md)

## Dataset

The independently audited **December 5, 2026** snapshot contains **2,358 trajectories** across **24 manipulation tasks** and **1,628 distinct official source episodes**. Training and validation share zero task names or source parents. Each trajectory references the right and wrist views.

| Disturbance | Train | Validation | Total |
| --- | ---: | ---: | ---: |
| D1 · Grasp target | 458 | 100 | 558 |
| D2 · Placement receiver | 500 | 100 | 600 |
| D3 · Workspace obstacle | 500 | 100 | 600 |
| D4 · Access door | 500 | 100 | 600 |
| **Total** | **1,958** | **400** | **2,358** |

The audit checked numerical arrays and time alignment for all 2,358 records and recomputed a full trajectory checksum for one record per task. It reported zero confirmed errors and seven findings for review. The manifest hashes identify the exact snapshot. [Production record](docs/evert-v2/production-record.md) · [Quality audit](docs/evert-v2/2026-12-05-quality-snapshot.md) · [Evidence and hashes](docs/evert-v2/evidence/2026-12-05/)

## Project Structure

| Module | Responsibility |
| --- | --- |
| [Generation CLI](scripts/generate.py) | List recipes, replay one intervention, and report its validated output. |
| [Discovery](evert/evert_disturbance_v2/discovery.py) and [D1–D4 proposals](evert/evert_disturbance_v2/interventions/) | Ground events, object roles and mutations in official demonstrations. |
| [Replay and annotation](evert/evert_disturbance_v2/worker.py) | Restore state, apply the change, render cameras, and label visible onset. |
| [Physical readback](evert/evert_disturbance_v2/physical_readback.py), [format validation](evert/evert_disturbance_v2/validate.py) and [admission](evert/evert_disturbance_v2/admission.py) | Reopen the trajectory, check its physics and contents, and publish the accepted record to its assigned split. |
| [Dataset audit tools](tools/evert/) | Independently inspect manifests, split membership, trajectories and camera timing. |

## Installation

```bash
git clone https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline.git
cd rpcl-disturbance-data-construction-pipeline
python3 scripts/generate.py --help
```

Recipe listing and setup use Python 3.11+ and its standard library. The December 5 replay environment recorded Python 3.11, RoboCasa 1.0.1, robosuite 1.5.2 and MuJoCo 3.3.1. On Linux, install these along with the release's replay helpers and ffprobe. Rendering also requires EGL and an authorized GPU. The archived release does not include an exact simulator build lock. [Runtime dependencies and source identity](evert/README.md) · [Upstream installation](https://robocasa.ai/docs/build/html/introduction/installation.html)

## Download Data and Assets

Install the official kitchen assets and download the RoboCasa datasets from the simulator environment. EVERT uses the **Composite Pretrain human** demonstrations, including the model XML, states, actions, annotations and source camera videos. [Official download guide](https://robocasa.ai/docs/build/html/datasets/using_datasets.html)

```bash
python -m robocasa.scripts.setup_macros
python -m robocasa.scripts.download_kitchen_assets
python -m robocasa.scripts.download_datasets --all
```

Obtain the matching EVERT release inputs separately. `CONFIG.json` defines replay and label settings, `QUEUE.json` holds the intervention recipes, and `TASK_SPLIT.json` assigns task ownership. Each recipe pins its official source files. Preserve those files and their recorded paths when reproducing an existing result.

## Quick Start

Point the CLI to the three release files, then select a recipe by its task, episode and event. In Bash, copy the ID from the last column when prompted.

```bash
export EVERT_INPUTS=/path/to/evert-release-inputs
python3 scripts/generate.py --inputs "$EVERT_INPUTS" --list
read -r -p 'Recipe ID: ' JOB_ID
python3 scripts/generate.py --inputs "$EVERT_INPUTS" --job "$JOB_ID" --out-root outputs --through validate
```

Add `--task "$TASK"` to `--list` to browse a single task. Use `--through setup` to prepare inputs or `--through check` for CPU verification. Use a fresh output root when repeating the same recipe. A successful `validate` prints `verified_manifest_row` and the admitted artifact's SHA256. To select a new event from an annotated episode, run [candidate discovery](docs/evert-v2/method.md#discover-a-new-intervention).

## Outputs

```text
outputs/<task>/<job-id>/
├── episode.hdf5            # Simulated RGB suffix, state, actions and transition labels
├── RESULT.json             # Generation outcome and trajectory digest
├── PHYSICAL_READBACK.json  # Independent physical evidence and decision
├── train_manifest.json     # Records assigned to training
└── val_manifest.json       # Records assigned to validation
```

After admission, these paths link to files in the run's `.replay/` directory. Keep the run at its recorded path because the manifests contain absolute paths. Reconstruct each camera stream from the official video before `B` and native 256×256 HDF5 frames from `B` onward. Mask the transition across this boundary. The first visible frame `F` labels transition `F−1`. Use the supervision-valid mask to distinguish known negatives from unknown labels. [HDF5 fields and masks](docs/evert-v2/method.md#read-the-example-as-a-hybrid-trajectory)

## Reproducibility

| Level | What it verifies | How to run it |
| --- | --- | --- |
| Offline tests | Family selection, geometry routines, CLI, manifests and publication logic on test inputs | [CI commands](.github/workflows/evert-reproducibility.yml) |
| Setup | Recipe fingerprint, task and split ownership, and input-file hashes | `--through setup` |
| CPU check | Nominal continuity against the official trajectory and intervention geometry | `--through check` |
| Full replay | Physically generate and render the disturbed trajectory to the official episode end | Generation phase of `--through validate` |
| Independent validation | Physical readback, file integrity and a matching admitted manifest row | Final phases of `--through validate` |

<details>
<summary><strong>Run the offline tests</strong></summary>

From the repository root, use the Python and NumPy versions exercised in CI.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r evert/requirements-offline.txt
python -m unittest discover -s evert -p 'test_evert*.py'
python -m unittest discover -s scripts -p 'test_generate.py'
python -m unittest discover -s tools/evert -p 'test_manifest_summary.py'
```

</details>

Record `git rev-parse HEAD`, the release and manifest hashes, and the simulator build used. This checkout has been tested offline and through setup with an archived recipe. A historical CPU check has a separate receipt. A fresh end-to-end replay still requires the matching external inputs and rendering environment. [Source provenance](evert/provenance.json) · [Archived CPU check](examples/evert-v2/README.md#read-the-result)

## Acknowledgements

RoboCasa provides the manipulation tasks, kitchen assets and human demonstrations. EVERT uses robosuite controllers and MuJoCo dynamics for replay. [RoboCasa](https://robocasa.ai/) · [robosuite](https://robosuite.ai/) · [MuJoCo](https://mujoco.org/)
