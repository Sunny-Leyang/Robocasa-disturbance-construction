# EVERT v2 source and regression tests

This directory contains the research generator from the supplied EVERT source archive. The [entrypoint](evert_disturbance_pipeline_v2.py) connects official parent discovery, nominal branching, intervention, two-camera rendering, physical readback and manifest publication. The specific procedures live in [discovery](evert_disturbance_v2/discovery.py), [worker](evert_disturbance_v2/worker.py), [physical readback](evert_disturbance_v2/physical_readback.py) and [admission](evert_disturbance_v2/admission.py).

## Reproduce the offline tests

From this directory on a POSIX system with Python 3.13, run the following commands. Linux with procfs provides full test coverage. Tests use temporary datasets and short-lived test processes.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-offline.txt
.venv/bin/python evert_disturbance_pipeline_v2.py --help
.venv/bin/python -m unittest discover -v -p 'test_evert*.py'
```

A clean macOS environment with CPython 3.13.5 and NumPy 2.3.1 passed 18 tests. One test for Linux process ownership requires procfs. The suite exercises candidate role grounding, support geometry, separate translation and rotation errors, contact limits, intervention identity, concurrent publication and progress timeouts. Physics simulation and rendering require the external research inputs described below.

## Reproduce a physical sample

A replay needs the official demonstration with model XML, simulator states, actions, object roles and original camera videos, the matching RoboCasa and robosuite assets, MuJoCo/EGL, and the project replay helpers loaded in `worker.dependencies`. These include native control cadence, gripper initialization, the state converter, the injection engine and the registry/annotation reader. A clean source checkout alone does not contain the production assets, their simulator environment, or the prepared experiment root.

The recipe key includes the resolved official source-root path, task, source episode, transition and mutation. Relocating identical files can change that key. For identity comparisons across machines, preserve the original manifest and compare the source file hashes, event and mutation alongside any newly assigned key.

An authorized replica must resolve the imports and fixed source-layout paths used in the snapshot, including the reference dataset queue used by discovery. The [measured method settings](method_settings.json) extract scientific and sampling fields from the recorded config. To repeat a published recipe, use the full matched CONFIG, source pins, TASK_SPLIT and QUEUE from that experiment, and a writable independent output root. The bootstrap defaults in `prepare` differ from the recorded run, for example 16 warm-up transitions versus the measured setting of 8. For a bounded replay on a replica, first verify the job's official parent, split, event, mutation and input hashes. From the source directory, the generator accepts the following sequence with `REPLAY_ROOT` pointing to that prepared copy and `JOB_ID` set to its exact queue ID.

```sh
python evert_disturbance_pipeline_v2.py --root "$REPLAY_ROOT" check --job "$JOB_ID"
```

Inspect the check receipt for `CPU_CONTINUITY_AND_GEOMETRY_PASS`. The CLI also emits a JSON receipt for a scientifically rejected job, so shell exit status alone cannot confirm the CPU gate. After a passing check and resource admission, run generation in the independent output root.

```sh
python evert_disturbance_pipeline_v2.py --root "$REPLAY_ROOT" generate --job "$JOB_ID"
```

Inspect the job's RESULT receipt after each command. For a generated trajectory, set `EPISODE_H5` to the emitted `episode.hdf5` path. Run the independent physical check, inspect its `PHYSICAL_READBACK_PASS` result, then validate and publish to the replica's manifests.

```sh
python evert_disturbance_pipeline_v2.py --root "$REPLAY_ROOT" physical-readback --hdf5 "$EPISODE_H5"
```

```sh
python evert_disturbance_pipeline_v2.py --root "$REPLAY_ROOT" validate --hdf5 "$EPISODE_H5"
```

Both checks are distinct from offline tests. A fresh physical replay has not been verified in this checkout.

## Verify source identity

Run `shasum -a 256 -c SOURCE.sha256` or `sha256sum -c SOURCE.sha256` from this directory to verify the 21 imported Python files. The [provenance record](provenance.json) gives each original archive member hash, the archive digest, the observed Dec 5 file hashes and the earlier release hashes. Six of 16 files observed by the independent audit had changed since that release receipt. All 16 match the observed version. Individual samples can be associated with several generator revisions during production. The source archive does not establish an upstream Git commit or the simulator build that generated each trajectory.

All generator modules, the entrypoint, the frame conversion helper and two test files retain their archive bytes. The supervisor test imports child-process code from this checkout and marks its Linux procfs case on platforms that support it. The scientific settings extract omits scheduling, private storage paths and machine-specific options. The full config digest in the provenance record identifies its source.
