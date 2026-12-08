# Reproduce one EVERT v2 recipe

The worked example changes the active pick target `food0` during FoodCleanup, training parent episode 27, event 55. Its horizontal displacement is approximately (+0.08485, −0.08485) m. The generator applies the displacement to the actual warmed object pose. Job ID `a1bc3eb4585b0046e715cf160885d1a91cb17a810fab3813f47e9e53a54f6c92` identifies the original recipe. The study design, four families and interpretation of supervision are described in the [method](../../docs/evert-v2/method.md).

## Required inputs

Use the [general Quick Start](../../README.md#quick-start) to select another task. This archived runner additionally supplies the job ID above as its default.

Provide the release's `CONFIG.json`, `QUEUE.json` and `TASK_SPLIT.json`. The archived recipe used config SHA256 `e8ae854120e1944a137692e0dd578d0991acbd363a218e275c8edac109bb25e8`. Simulation also needs the official episode and its source pins, the matching replay helpers and RoboCasa assets. Rendering requires an authorized EGL allocation. See the [replay dependencies](../../evert/README.md#reproduce-a-physical-sample).

## Run from the repository root

Set `EVERT_INPUTS` to the directory holding the three release files. These commands write beneath a new temporary directory. The default `setup` stage needs only the Python standard library. It verifies the job fingerprint, checks the recorded task and episode against the recipe's source pin, confirms split ownership and prints the input hashes. The CPU stage reads the official episode files. An existing output or a destination inside the input tree is refused.

```bash
export EVERT_INPUTS=/path/to/private-release-inputs
TRIAL_PARENT="$(mktemp -d)"
python3 examples/evert-v2/reproduce_one.py \
  --inputs "$EVERT_INPUTS" --out "$TRIAL_PARENT/setup"
```

Run the following command once the episode, runtime and approved rendering resources are available. `--through check` runs only the CPU nominal continuity and geometry check. `--through validate` executes that same check, generates the full official horizon, performs independent physical readback and runs format validation in separate processes. Pass `--job <full-job-id>` to select another frozen recipe. Each invocation needs a fresh output.

```bash
python3 examples/evert-v2/reproduce_one.py --through validate \
  --inputs "$EVERT_INPUTS" --out "$TRIAL_PARENT/full"
```

## Read the result

A completed CPU check records `CPU_CONTINUITY_AND_GEOMETRY_PASS` in `checks/<job>_<config-hash>/RESULT.json`. Full generation writes `samples/D1/<job>/episode.hdf5` plus `RESULT.json`. A physical decision of `REQUIRES_PHYSICAL_REVIEW` stops this example and preserves its evidence. Format validation can also finish with zero admitted rows, for example when fused visible onset remains unknown. The helper prints `verified_manifest_row` only after it checks the job's Parent, output path and matching generation, independent-readback and manifest artifact hashes. A single admitted row supports physical injection and onset dataset membership. Model training requires its own supervision and split evaluation. [Publication code](../../evert/evert_disturbance_v2/admission.py)

The recorded CPU smoke for this recipe finished on 2026-12-06 at 00:36:56 UTC with `CPU_CONTINUITY_AND_GEOMETRY_PASS`. The stored last-warmup maximum EEF position error was about 0.0196 mm. The archived smoke used `check_only=True, smoke_steps=1`. Its receipt covers the pre-injection check only. The repository preparation exercise reconstructed the single-job input using the archived job and config and the task ownership observed in the frozen manifests. A clean-machine Full and independent readback still require the external inputs above.
