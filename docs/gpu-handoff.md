# CPU discovery and external GPU stage handoff

This page explains the supplied **November 20, 2026 handoff**, including its later v2 device/model supplement. It is a dated handoff review, not a new GPU execution report. The source document and metadata ZIP are identified by SHA-256 in [the review record](../provenance/handoff-review-20261120.json). The original ZIP is kept outside Git: it contains operational paths and historical records, while the repository includes only selected summaries and an offline checker.

## Choose the right execution path

| Purpose | Interface and evidence | Current boundary |
| --- | --- | --- |
| Inspect a downloaded demonstration | Official downloader and the [parent/event planner](select-parent.md) | Temporal eligibility; no physical certification |
| Check a known frozen example in another matched environment | [D2 StoreLeftoversInBowl episode 88, event 190](d2-walkthrough.md), isolated launcher and `rpcl-run queue` | Prior single-family full/queue evidence; exact archive/runtime inputs required |
| Qualify a newly selected task/parent | Local admission coordinator, immutable stage Spec and leased external GPU worker | Two exported D3 jobs allow Static only; package issues below block direct use of this ZIP |
| Reproduce a recent production full | Its exact task-specific wrapper, observer, contracts and independent reader | Catalog evidence below; these jobs are not configured by this checkout's example queue |

The generic `generate_robocasa_disturbance.py` and current event-injection source are lower-level tools. Matching their command-line flags or version numbers does not reproduce a task-specific frozen execution. The D4 DryDrinkware publication adapter, in particular, is not a generic `rpcl-run` job.

## Latest successful fulls recorded in the handoff

The catalog selects examples using matching authoritative readback SHA and first acceptance time, not directory modification time. The following are **reported historical engineering results**, not rollouts repeated during this repository update. Complete HDF5 and model payloads are absent from the ZIP.

| Family | Task | Episode | Event transition | Full frames | Catalog full SHA-256 |
| --- | --- | ---: | ---: | ---: | --- |
| D1 | LoadDishwasher | 54 | 485 | 886 | `0d89f1f9efabd9864e153f4c9b8a0681d147e9fdce81c201a369b421d976ffba` |
| D2 | DeliverStraw | 33 | 627 | 826 | `786802fa41489d7f4abc406afbe8188824e10b640bea8cf505ce037080008345` |
| D3 | GatherCuttingTools | 38 | 604 | 923 | `a8110855562a77a0bc2387f0f61a645b063a3c3ff7860072cfa4100318770b23` |
| D4 | DryDrinkware | 51 | 192 | 502 | `31c4d7bfece5715f9eef7e8b74ca3c543cd1e41c6518c274bd47b9bf7af08983` |

The catalog records `INDEPENDENT_READBACK_PASS` for each. Its D4 `readback_references_historical_probe_scope` flag is true; retain that scope qualification when interpreting the record. Readback, physical-content and configuration hashes are preserved in the review JSON. This update did not independently read those full HDF5 files or adjudicate their training eligibility.

The supplied document preserves 156 formal full records, 10 `VAL_PROBE` and 54 `LEGACY_VALID` records separately, with zero new fulls or external returns during its handoff preparation. These categories must not be added together as a new accepted training dataset.

## Current roster versus historical examples

The handoff reports a later **Q9 task-unique assignment**: StackBowlsCabinet is assigned to D4; its historical D1 full does not automatically credit the new D1 roster. It also identifies the KettleBoiling and SteamInMicrowave examples as legacy under the current plan. This changes current cohort eligibility, not their official Pretrain source membership or the validity of preserving their old replay evidence.

Consequently, the repository's original D1 and D3 walkthroughs remain historical replay guides. Use **only `--family D2`** for the recommended archived smoke test, after verifying resources and mounts. Do not run the default four-example queue as new training-data construction. The [earlier roster table](generation-pipeline.md#2-admit-a-taskfamily-pair) remains a dated proposal, not a final assignment registry. Original registry, quota and historical results are preserved; Q9 reconciliation still requires the authoritative versioned assignment and parent/split checks.

## Two exported jobs: Static only

| Family/task | Parent episode | Event transition | Allowed stage | Recorded split |
| --- | ---: | ---: | --- | --- |
| D3 PlaceFoodInBowls | 32 | 911 | `STATIC_ONLY` | `SPLIT_UNASSIGNED`, proposed train |
| D3 PlaceFoodInBowls | 76 | 727 | `STATIC_ONLY` | `SPLIT_UNASSIGNED`, proposed train |

Both bind an independent `distr_counter` obstacle and a 17-frame single-subtask place window. Source/role checks do not establish a safe mutation, mesh/support/visibility pass or a training split. Prefix remains `PENDING_STATIC_PASS`; full remains `PENDING_STATIC_AND_CONTINUOUS_PREFIX_PASS`.

The supplied asset-closure report lists 295 and 248 asset paths respectively, 466 unique files across the pair, totaling 177,617,955 bytes. Those assets are **not included**. Their original reported SHA checks are CPU provenance, not geometry or Static passes. The metadata-to-job binding defects below must be resolved before relying on that closure on another machine.

## Inspect the supplied metadata without executing jobs

From this checkout, provide the path to your authorized ZIP copy:

```sh
printf "Path to RPCL_GPU_HANDOFF_METADATA.v1.zip: "
IFS= read -r BUNDLE
python3 integration/audit_handoff_metadata.py "$BUNDLE"
```

The checker uses only Python's standard library. It reads ZIP metadata and embedded files without extraction, importing bundled code, accessing production paths, creating a simulator, claiming a job or touching a ledger. It checks CRC, member paths, the 79-entry small-dependency checksum list and job/model manifest bindings. It does not check external source/mesh bytes or grant GPU access.

For the supplied ZIP with SHA-256 `ababe417d384357805ce2106805b12a88d0027dccfa5fa30b49a68998ee34fc4`, the observed result is **`BLOCKED_PACKAGE_BINDINGS` (exit 2)**:

1. `READY_FOR_GPU.v1.json` is an array. The included `exchange.py::rows` expects an object with a `jobs` key, so its actual index read raises `TypeError`. Merely wrapping the array is insufficient: the coordinator also requires its original candidate IDs, statuses and manifest hashes.
2. Both `MODEL_INPUTS.v1.json` records name Job manifest SHAs that differ from the actual `jobs/<id>/READY_FOR_GPU.json` bytes in this ZIP. The checked values are in the review JSON. The cause is unresolved; do not replace the expected SHA with the observed SHA to force a pass.
3. The prose references `DEPENDENCIES.v1.json`, but that member is absent. The included `FROZEN_DEPENDENCIES_SMALL.sha256` is present and all 79 listed files match their archived bytes.

Six archived exchange fixture tests passed in a disposable local directory. Their synthetic index has the expected object shape, so they do not validate the exported index or the actual model bindings. Preserve this failed export as evidence. The smallest correction is a **new versioned export from the authoritative coordinator**, with the original coordinator index and mutually consistent immutable Job/model bindings, followed by the same offline checks. This repository update does not modify the input ZIP or production contracts to repair it.

## Environment and resource boundary

The handoff reports Python 3.11.11, MuJoCo 3.3.1, RoboCasa 1.0.1, robosuite 1.5.2 and Torch 2.4.1+cu121, along with the additional package versions in the review JSON. A package version table is not an import-path or source-patch lock. Workers must resolve their own frozen runtime first, then the matched mesh adapter, project RoboCasa and actual robosuite implementation. Record module `__file__`, required interfaces and per-file hashes on the executor.

The laboratory's `/data` bind maps to its host's `/data0/dataset`. `/workspace/robocasa` and `/opt/conda` are container-layer paths, not established host directories. The base image alone omits the running container's writable layer and all bind-mounted data. No complete portable source/model/runtime image is supplied by this metadata ZIP.

The recorded device probe at **2026-11-20 22:13:51 EST** failed opening NVIDIA devices with `EPERM`, and NVML failed; CUDA was `NOT_RUN_DEVICE_OPEN_FAILED`. This is evidence from that probe, not a new live availability check. No external PhD GPU environment was confirmed. Do not interpret historical GPU1 replay receipts as a current reservation.

Before a new GPU stage, the executor needs an actual reservation, UUID/PCI identity, verified EGL/CUDA mapping, compatible native cadence, read-only input mounts, persistent output storage and applicable locks/resource guard. The handoff's production policy permits one worker, with a 200 GiB disk reserve and 12 GiB predicted attempt budget; GPU startup free-memory checks alone do not guarantee sufficient capacity. Some factories still require host GPU index 0 and the local dispatcher lease lineage. A different host needs an explicit versioned resource/lease adapter; falsifying the GPU index or inherited lock evidence is invalid.

## Coordinator → executor → local validation

1. **Local CPU discovery:** resolve official source membership, role, annotations, temporal window and candidate evidence. A definition/metadata hint does not establish physical applicability. The handoff's 168-task × 4-family matrix is a discovery inventory; only 27 task roots were matched locally, and missing mounts are not permanent rejection.
2. **Freeze and claim:** the authoritative coordinator alone atomically claims an existing candidate. A successful claim prevents duplicate local/external dispatch. This is a state-changing production operation, so the documentation update does not invoke it.
3. **Execute only the leased stage:** the external worker uses the exact Spec, real resource binding and fresh isolated output. A Static pass permits local preparation of a new prefix Spec; it does not allow the executor to invent a Full job. Continuous-prefix and full gates remain family/task-specific.
4. **Return artifacts:** include the schema-defined identity, lease binding, parent, source/Spec fingerprints, actual environment/GPU evidence, stage outcome, timing, logs, receipts and file SHAs. Treat the lease token as private operational material and never commit actual claim/return bundles to Git. A full return requires the genuine full and native evidence, not just an event crop.
5. **Receive without acceptance:** returned results first become `RETURNED_UNVERIFIED`, with the candidate pending local validation. A remote `PASS` does not modify formal full counts, assign training labels or admit a task.
6. **Validate locally:** the coordinator applies the original stage reader, source/split/parent checks, full independent readback and physical-content deduplication before any formal registration. Recovery after a lost executor requires confirming the old worker stopped; lease timeout does not authorize automatic duplicate execution.

The offline structural command remains:

```sh
rpcl-validate-full --evidence-only "$FULL"
```

Set `FULL` to the isolated returned HDF5. It checks recorded structure/alignment. It does not replace the task-specific independent reader, physical QA or training release gates. Exact reproduction can match existing physical content and therefore need not increase any quota. Labels, masks, nominal/hard-negative pairing, loader eligibility and camera/clock alignment remain separate release requirements.
