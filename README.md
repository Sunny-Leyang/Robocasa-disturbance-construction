# RoboCasa Disturbance Generation

EVERT replays a RoboCasa demonstration with one change: move the grasp target (D1), shift the receiving object (D2), introduce an obstacle (D3), or change a door angle (D4). Paired nominal and disturbed views identify when the change first becomes visible. The resulting data can train or evaluate a disturbance detector using the robot’s right and wrist cameras.

## Table of Contents

- [Project Structure](#project-structure)
- [Installation](#installation)
- [Download Data and Assets](#download-data-and-assets)
- [Quick Start](#quick-start)
- [Usage](#usage)
  - [Trajectory Generation](#trajectory-generation)
  - [Outputs](#outputs)
- [Citation](#citation)

## Project Structure

```text
.github/workflows/    # Offline reproduction tests
docs/evert-v2/        # Generation method and dated audit evidence
evert/                # Generator, physical readback, and regression tests
examples/evert-v2/    # Single-recipe runner
runtime/              # Archived RPCL replay helpers used for reference
tools/evert/          # Independent manifest and trajectory checks
```

Start with the [generation method](docs/evert-v2/method.md) or the [single-recipe example](examples/evert-v2/README.md).

## Installation

```bash
git clone https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline.git
cd rpcl-disturbance-data-construction-pipeline
git rev-parse HEAD           # Record the revision used for this run
python3 examples/evert-v2/reproduce_one.py --help
```

The runner accepts Python 3.11+. To render trajectories, use a matching Linux RoboCasa/robosuite environment with MuJoCo, EGL, ffprobe and the EVERT replay helpers. The [runtime and input requirements](examples/evert-v2/README.md#required-inputs) list the external dependencies and expected paths.

## Download Data and Assets

Install the [RoboCasa simulation assets](https://robocasa.ai/docs/introduction/installation.html). For the example below, download FoodCleanup and select its **Composite Pretrain human** demonstration, episode 27.

```bash
python -m robocasa.scripts.download_datasets --tasks FoodCleanup
export EVERT_INPUTS=/path/to/evert-release-inputs
```

Obtain the matching EVERT release files separately and point `EVERT_INPUTS` to the directory containing `CONFIG.json`, `QUEUE.json`, and `TASK_SPLIT.json`. The recipe records which source files and hashes the run expects.

## Quick Start

Move the object `food0` just before the robot picks it up at event 55. Run from the repository root in the simulation environment.

```bash
mkdir -p outputs
python examples/evert-v2/reproduce_one.py \
  --inputs "$EVERT_INPUTS" --out outputs/foodcleanup-ep27 --through validate
```

This checks the nominal replay, generates the disturbed trajectory and independently reads it back. A successful run prints `verified_manifest_row` and the artifact SHA256.

## Usage

### Trajectory Generation

Select another intervention with its full job ID from `QUEUE.json`. Use a new output directory for each run.

```bash
python examples/evert-v2/reproduce_one.py \
  --inputs "$EVERT_INPUTS" --job "$JOB_ID" --out outputs/another-recipe --through validate
```

Use `--through setup` to verify and copy the recipe, `--through check` to stop after CPU continuity and geometry checks, or `--through validate` for the full run. See the [generation method](docs/evert-v2/method.md) for event timing and camera-specific labels.

### Outputs

```text
outputs/foodcleanup-ep27/
├── samples/D1/<job-id>/
│   ├── episode.hdf5            # Simulated suffix, states, actions, and labels
│   ├── RESULT.json             # Generation result
│   └── PHYSICAL_READBACK.json  # Independent physical check
├── train_manifest.json         # One admitted sequence for this example
└── val_manifest.json           # Empty for this training recipe
```

To reconstruct the full RGB sequence, read the official camera videos before the branch point and the HDF5 frames from the branch point onward. The fused label marks the first visible change in either camera and its short positive interval. [Output and label conventions](docs/evert-v2/method.md#read-the-example-as-a-hybrid-trajectory)

## Citation

For reproducibility, reference the [generator revision](https://github.com/Sunny-Leyang/rpcl-disturbance-data-construction-pipeline/commit/a1037f9f65b2f7979b10ff7f8b4159ead5f61969) and record the SHA256 of the manifests used.
