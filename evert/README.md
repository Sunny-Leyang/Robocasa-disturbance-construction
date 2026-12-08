# EVERT v2 generator

The generator replays a recorded RoboCasa demonstration with one external intervention. Each family has its own candidate selection code in [interventions/](evert_disturbance_v2/interventions/). All four use the same [replay worker](evert_disturbance_v2/worker.py), [independent physical readback](evert_disturbance_v2/physical_readback.py) and [manifest admission](evert_disturbance_v2/admission.py). The [generation method](../docs/evert-v2/method.md) explains how to choose an event and interpret the labels.

## Reproduce the offline tests

Run these commands from this directory with Python 3.13. The tests cover role selection, geometry, continuity, contact checks and manifest publication. The Linux process-ownership test requires procfs.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-offline.txt
.venv/bin/python -m unittest discover -v -p 'test_evert*.py'
```

## Reproduce a physical sample

The [Quick Start](../README.md#quick-start) uses a recipe from a frozen release. Obtain `CONFIG.json`, `QUEUE.json`, `TASK_SPLIT.json` and the release-matched replay helpers from the release maintainer. The [settings extract](method_settings.json) omits runtime parameters. Use the complete configuration when reproducing a recipe.

The environment observed with the December 5 audited manifests used Python 3.11, RoboCasa 1.0.1, robosuite 1.5.2 and MuJoCo 3.3.1. NumPy 2.2.5, h5py 3.16.0, PyArrow 24.0.0 and PyAV 18.0.0 were also recorded. The source revisions of RoboCasa and robosuite and a complete dependency lock were unavailable. Obtain the compatible source trees, scene assets and controller configuration for the release. [Recorded versions and inventory hashes](provenance.json)

| Stage | Additional inputs |
| --- | --- |
| CPU check | The official episode's model XML, metadata, task definition, simulator states, actions, annotated Parquet and both original MP4s. The worker uses ffprobe to check camera presentation times. Provide NumPy, h5py, pandas, PyArrow, imageio, RoboCasa, robosuite and MuJoCo alongside the release's injection engine, native-step helper, gripper initializer, annotation reader and state converter. |
| Full replay | A Linux EGL rendering environment, PyOpenGL and the authorized GPU selected in the configuration. Keep Python assertions enabled for replay and validation. |
| Independent validation | The hybrid layout reader `rpcl_v1.generated_disturbance_data` with its package dependencies, and the matching `robocasa_lerobot_to_rpcl` converter including OpenCV. Use the release's helper revisions; the repository's [reference copies](../runtime/) cover only part of this environment. |

For a relocated release environment, set the search paths before invoking discovery or the [general command](../scripts/generate.py). Each entry in `EVERT_RUNTIME_PATH` is a Python import root, in priority order. Include the parent of `rpcl_v1/` in this list. The worker verifies the imported controller-frame helper against the copy in this repository.

```sh
export EVERT_RUNTIME_PATH="/path/to/replay-helpers:/path/to/gripper-helpers:/path/to/loader-parent"
export RPCL_V2_REGISTRY="/path/to/robocasa/robocasa/utils/dataset_registry.py"
export EVERT_DATASET_ROOT="/path/to/official-dataset-root"
```

`EVERT_DATASET_ROOT` locates demonstrations for **new discovery**. Frozen recipes retain their original source-root and task-definition paths. Make the original files available at those recorded paths to reproduce their identity. The worker checks their hashes before replay. Changing the paths inside a frozen recipe changes its fingerprint.

## Verify source identity

Run `shasum -a 256 -c SOURCE.sha256` from this directory to verify the source files listed for this checkout. Record the Git revision alongside that checksum list when sharing a result.

The [provenance record](provenance.json) identifies the original source archive by SHA256 and preserves the file hashes observed during its audit. Those observations describe the archived files. This checkout organizes candidate selection into four family modules under `interventions/`. To identify the generator used for a trajectory, use its own code snapshot and the corresponding release inputs.
