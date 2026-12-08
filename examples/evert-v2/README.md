# Reproduce one EVERT v2 recipe

The worked example changes the active pick target `food0` during FoodCleanup, training parent episode 27, event 55. Its horizontal displacement is approximately (+0.08485, −0.08485) m. The generator applies the displacement to the actual warmed object pose. Job ID `a1bc3eb4585b0046e715cf160885d1a91cb17a810fab3813f47e9e53a54f6c92` identifies the original recipe. The study design, four families and interpretation of supervision are described in the [method](../../docs/evert-v2/method.md).

## Required inputs

| Input | What to provide |
| --- | --- |
| Frozen experiment inputs | One release's `CONFIG.json`, `QUEUE.json`, and `TASK_SPLIT.json` with the selected job and its official ownership. Preserve the input files and record their SHA256. The worker takes thresholds and calibration from this configuration. The archived configuration for the worked example has SHA256 `e8ae854120e1944a137692e0dd578d0991acbd363a218e275c8edac109bb25e8`. |
| Official source | Matching Composite Pretrain human episode, including metadata, task definition, model XML, simulator states, actions, subtask annotations and both original RGB streams. Preserve the paths and hashes in `source_pin`. |
| Simulator and code | For physics, provide Linux, the matching RoboCasa/robosuite, MuJoCo assets, ffprobe on PATH, project replay engine, native-cadence helper, gripper initializer, frame transform and EVERT hybrid loader. The archived code resolves several of these through absolute paths. A Linux machine can expose matching trees at those locations using read-only mounts. The original service is unnecessary for a single recipe. See the [worker imports](../../evert/evert_disturbance_v2/worker.py) and [format validator imports](../../evert/evert_disturbance_v2/validate.py). |
| Compute and output | Use Python 3.11+ with assertions enabled, the original runtime dependencies and a writable experiment directory. The full branch requires an authorized EGL GPU corresponding to `CONFIG.json` and enough storage for the configured reserve and output. Use this example on an isolated allocation. Shared production jobs should go through their normal scheduler. |

## Run from the repository root

Set `EVERT_INPUTS` to the directory holding the three release files. These commands write beneath a new temporary directory. The default `setup` stage needs only the Python standard library. It checks the selected job's fingerprint, source identity and task ownership and prints the three input hashes. An existing output or a destination inside the input tree is refused.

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
