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

The [Quick Start](../README.md#quick-start) runs a selected recipe from a frozen release. Provide the matching `CONFIG.json`, `QUEUE.json`, `TASK_SPLIT.json` and official episode files. The simulator also needs the original model XML, controller configuration, compatible RoboCasa/robosuite assets, MuJoCo/EGL, ffprobe and the replay helpers loaded by the [worker](evert_disturbance_v2/worker.py). The source pins and helper imports refer to specific filesystem paths. [Runtime and input requirements](../examples/evert-v2/README.md#required-inputs)

Preserve the inputs when comparing results across machines. The recipe identity includes the resolved source path. If an episode was relocated, compare its file hashes, event and mutation alongside its recipe key. Use the complete release configuration for replay. The [scientific settings extract](method_settings.json) documents the measured values but omits runtime settings.

## Verify source identity

Run `shasum -a 256 -c SOURCE.sha256` from this directory to verify the source files listed for this checkout. Record the Git revision alongside that checksum list when sharing a result.

The [provenance record](provenance.json) identifies the original source archive by SHA256 and preserves the file hashes observed during its audit. Those observations describe the archived files. This checkout organizes candidate selection into four family modules under `interventions/`. To identify the generator used for a trajectory, use its own code snapshot and the corresponding release inputs.
