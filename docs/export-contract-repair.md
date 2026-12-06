# Disturbance export and training-release safeguards — November 21, 2026

This version adds CPU-tested export and postprocess safeguards. It does not
alter a frozen historical Job, physical contract, action sequence, Source
Fidelity limit, geometry gate, split, production Ledger, or accepted count.
The 156 engineering Fulls remain archival inputs, not approved training labels.

## New behavior

- Source Parquet, states and both action arrays must have equal lengths. A
  mismatched episode fails before simulation instead of being truncated.
- `next.reward` and `next.done` retain actual native-interval results; nominal
  results remain in `source_next.*`. Frame-aligned `runtime_result_valid` is
  false for the final frame, which has no outgoing action. Source success is
  never substituted for a disturbed outcome.
- New exports retain `source_frame_index`, `source_native_time`, and actual
  `runtime_sim_time`. These are distinct from Source Parquet/media timestamps.
- Fixed event-interval arrays remain explicitly legacy and nontraining.
  `disturbance_supervision_valid` is all false pending an approved scientific
  protocol; unknown segments are not verified negative examples.
- The actual pending-archive handler adds a separate `disturbance_release`
  metadata block. Old engineering manifests can still be reopened unchanged.
- The Completion label builder rejects injected Fulls before copying, deleting
  a destination, or overwriting labels.
- `rpcl-inspect-disturbance` creates additive metadata for a **genuine Full**.
  It reads small arrays and headers, not RGB payloads. A 17-frame derivative is
  inspected by the existing window validator, not this Full-only command.
- `rpcl-check-disturbance-release` recomputes metadata release blockers.
  `rpcl-check-disturbance-training-manifest` checks per-sample metadata SHA,
  Task/Parent/split binding and a separately approved protocol SHA. This is a
  future Loader preflight, not a tensor sampler or permission to start training.

An engineering PASS, a human QA decision, an onset label and a training Accepted
Set are independent records. The current data remain blocked for training:
onset/masks, native-render/media projection and clock equivalence, final global
Task/Split and the actual training sampler require their own acceptance.

## Verified CPU regression

The original `robocasa365` Python 3.11 environment ran **44 tests**, including
the 11 real historical crossing-mask records, actual serialization and
postprocess functions, lossless window extraction, protected split and
Legacy/Probe handling. No simulator or GPU rollout was executed by these tests.

The exact tested source snapshot and receipt are in:

```text
/data/rpcl/rpcl_disturbance_contract_repair_20261121_v1/code_candidate_v2/
  INPUT_CODE_SHA256.json
  CPU_INTEGRATION_RECEIPT.v1.json
```

Reproduce only the CPU regression inside the original container:

```bash
docker exec -e CUDA_VISIBLE_DEVICES= -e MUJOCO_GL=disable \
  -e PYTHONDONTWRITEBYTECODE=1 \
  -e PYTHONPATH=/data/rpcl/rpcl_disturbance_contract_repair_20261121_v1/code_candidate_v2/runtime:/data/rpcl/rpcl_disturbance_contract_repair_20261121_v1/code_candidate_v2/analysis_tests \
  -e RPCL_HISTORICAL_BOUNDARY_RECORDS=/data/rpcl/rpcl_disturbance_contract_repair_20261121_v1/code_candidate_v2/fixtures/BOUNDARY_RECORDS.v1.json \
  robocasa365 /opt/conda/bin/python -B -m unittest -v \
  test_export_semantics_integration test_ledger test_validator \
  test_disturbance_release_contract_v1
```

## Production integration boundary and rollback

The operational Task Admission has per-Task Full factories and immutable
runtime/runner/Broker pins. Placing this code in a directory does not switch
them. A future factory must freeze the reviewed successor code and its new
execution/dependency hashes, preserve the original scientific parameters,
and pass the existing Broker and GPU resource gates. Existing Specs must not
be edited to substitute new code under old hashes. No such live GPU-factory
switch or new physical regression is claimed by this version.

Historical reproduction can continue from the preceding code commit and its
frozen hashes. Do not revert or overwrite historical data to roll back code.
The additive release records are nontraining derivatives and need not be
deleted when a future successor is rejected.
