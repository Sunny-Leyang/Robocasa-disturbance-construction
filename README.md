# Learning to detect disturbances in robot manipulation

EVERT v2 builds controlled changes to official RoboCasa demonstrations. The robot keeps executing the recorded actions while the simulator moves a grasp target, shifts a destination, introduces an obstacle or changes a cabinet door angle. The dataset lets researchers ask **when a change first becomes visible to the robot, from which camera, and whether a detector generalizes to an unseen task**.

For example, consider a robot reaching for an object. If the object moves just before contact, the right camera may see the displacement before the wrist camera does. The generator compares each disturbed view with a matched nominal simulation to find the first visible change. A detector can train on recent images, robot state and actions, then measure onset recall, detection delay and false alerts on held-out tasks. The generated target supervises visible change. A claim about physical inconsistency, task failure or the need to verify would require corresponding ground truth. [Interventions, label writer and window semantics](docs/evert-v2/method.md)

## How an example is made

| Stage | What to reproduce |
| --- | --- |
| Select a parent | Bind an official Composite Pretrain task, episode, subtask, split and target. Keep variants of each parent together. |
| Restore and intervene | Restore the source state, initialize the controller in its declared coordinate frame, check nominal continuity, and apply the family-specific change at the recorded event. |
| Observe the effect | Replay recorded actions. Compare the disturbed and nominal simulations in the same camera at the same frame. Combine right and wrist evidence according to the target. |
| Read back and publish | Bind the simulated HDF5 suffix to the official video prefix, verify frame and action alignment, and record the artifact and physical-readback hashes in the split manifest. |

**Start with the [generation method](docs/evert-v2/method.md)** for the four intervention definitions, frame indexing, geometry, masking and sampling. The [single-recipe example](examples/evert-v2/README.md) follows one identified source episode through the generator.

## Reproduce a result

A clean checkout supports offline checks on CPU. From the repository root, the first command runs the actual manifest-counting code on controlled fixtures, including invalid inputs. The second inspects the generator's CLI. Neither command requires the dataset.

```sh
python3 -m unittest discover -s tools/evert -p 'test_manifest_summary.py' -v
python3 evert/evert_disturbance_pipeline_v2.py --help
```

| What you have | What you can reproduce | Entry point |
| --- | --- | --- |
| Python and this checkout | Generator logic tests, including support geometry, fidelity and admission | [Pinned offline environment and source identity](evert/README.md) |
| Two EVERT manifests | Recompute counts by family, split and task, parent coverage, duplicates and leakage. Compare the hashes to the dated reference. | [Manifest comparison](tools/evert/README.md) |
| Official source, recipe/config and the matching simulation runtime | Run a single isolated intervention and inspect the resulting receipts. The walkthrough names the external assets and helpers that the archived generator resolves at fixed paths. | [One-recipe reproduction](examples/evert-v2/README.md) |
| Published samples, source media and validation receipts | Audit numeric arrays, camera timing, supervision masks and hybrid loading against the published records. | [Dataset audit](tools/evert/README.md) |

## A camera comparison you can reproduce from the archive

The frozen audit counted **150 wrist-only onsets**, compared with 769 right-only and 1,439 visible in both views. A fused label can therefore ask a right-only model to detect an event its input never showed during the onset probe. For a single-view experiment use the matching camera label and validity mask. Use both cameras to evaluate the fused target.

```sh
python3 - <<'PYCODE'
import json
from pathlib import Path

archive = Path("docs/evert-v2/evidence/2026-12-05/quality_summary.selected.json")
counts = json.loads(archive.read_bytes())["loader_anchor_label_census"]
for group in ("agent", "wrist", "both"):
    print(group, counts[f"camera_onset_sequences/{group}"])
PYCODE
```

## Where the code lives

| Path | Purpose |
| --- | --- |
| [evert/](evert/) | EVERT v2 generator, candidate search, worker, readback, admission and upstream regressions |
| [examples/evert-v2/](examples/evert-v2/) | Isolated worked example with explicit prerequisites |
| [tools/evert/](tools/evert/) | Independent analysis of the manifests and dataset |
| [docs/evert-v2/](docs/evert-v2/) | Method, dated generation record and compact audit evidence |
| [Historical RPCL guide](docs/historical-rpcl-guide.md) | Earlier pipelines, Stage B tooling, frozen examples, and instructions for the top-level runtime and integration directories |

**Experiment results are dated separately from the method.** The [production record](docs/evert-v2/production-record.md) identifies the latest verified manifest pair and records the limits of the live status check. The [evidence archive](docs/evert-v2/evidence/2026-12-05/README.md) identifies which hashes, labels and loader outputs were measured.
