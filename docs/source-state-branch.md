# Source-State Branching: experimental execution boundary

The original `8fe00e8` work restores recorded event time/qpos/qvel and tests a short simulated continuation. It does not reconstruct unrecorded controller goals, actuator history, mocap history or warm-start state. Current-pose controller initialization is new initialization, not recovered collection history. The recorded CPU intervention probe is not a genuine full or an accepted training sample.

The [versioned production amendment](../diagnostics/source_state_branch_v1/PROTOCOL_AMENDMENT_DRAFT.v1.txt) remains **DRAFT / NOT APPROVED FOR OFFICIAL PRODUCTION**. Current Q9 QA requires a successful unperturbed prefix before attributing changes to an intervention. No GitHub push approves a new scientific execution mode or changes that requirement.

## Completed engineering continuation after Git synchronization

`diagnostics/source_state_branch_v1/branch_window_provenance_v1.py` adds an isolated fail-closed provenance check for experimental suffix windows. It reuses `rpcl_window_context_v1.validate_window_context`, preserving its eight-transition/nine-frame, contiguous clock, stage, camera and single-subtask checks. It additionally requires:

- A declared `SOURCE_STATE_BRANCH` execution and `SIMULATED_SUFFIX` artifact, with no claim that the historical prefix was simulated.
- Parent, source mapping, execution identity and an explicit seam at source frame `E-1` for a branch beginning at `E`.
- Per-frame distinction between `OFFICIAL_PREFIX_REFERENCE` and `SIMULATED_BRANCH`, with each branch frame bound to the same execution.
- Every selected window wholly within the simulated suffix. A referenced official prefix cannot silently supply pre-event context across the seam.

For a branch starting at source frame E, a causal eight-transition suffix window first ends at E+8. This restriction can exclude early event-onset context. It therefore establishes a conservative engineering boundary, not an approved solution to onset supervision. A different scientific treatment of mixed-origin context would require a versioned protocol decision and its own evidence.

The helper returns `genuine_full=false`, `labels_created=false` and `release_granted=false`, even when its provenance check passes. It is not wired into the deployed loader or production admission. Seven new provenance regression tests plus the four existing restore tests passed locally:

```sh
PYTHONPATH=runtime:diagnostics/source_state_branch_v1 \
  .venv/bin/python -m unittest discover \
  -s diagnostics/source_state_branch_v1 -p 'test*.py'
```

These tests use synthetic metadata and do not replay physics, render frames, approve continuity or validate a complete branch dataset.

## GPU access diagnosis

At the recorded November 24 observation, host device opens/NVML worked while the existing production container's device opens failed with EPERM. A short-lived isolated container using the registered NVIDIA runtime and GPU0 successfully queried NVML. It mounted no datasets, ran no GPU compute/simulation, and was removed. The production container's start time was unchanged and it remained running. See the [isolated access receipt](../provenance/gpu-isolated-access-20261124.json).

This establishes an available standard-runtime device-query route. It does not establish an EGL/CUDA simulation environment, valid reservation for a physical job, all matched writable-layer dependencies, or original broker/lock lineage in the new container. Existing production device permissions were not changed. No container restart, cgroup/driver change, dataset rescheduling or SwanLab update occurred.

## Conditions still missing for the first new full

1. Match an isolated executor's actual imports, patches, meshes and frozen inputs and verify EGL/native timing under its real GPU reservation and applicable broker/resource policy. A working NVML query alone is insufficient.
2. Retain approved Replay gates, or obtain an applicable versioned Branching contract with explicit measurable nominal-continuity criteria. The existing 16-transition diagnostic is not silently promoted to the production gate.
3. Implement complete branch/full artifact semantics and real media/source-clock provenance. Enforce the seam rule in actual schema/loader integration, not only this standalone helper.
4. Execute a genuinely new, eligible frozen job and apply the original independent reader, geometry/contact/support/visibility gates, physical-content deduplication and separate acceptance dimensions.

No new full, accepted sample or training-eligible increment was obtained in this continuation. Targets remain 600 per family, 2,400 total and 24 unique Q9 tasks. Training remains blocked by the existing final-dataset and supervision restrictions.
