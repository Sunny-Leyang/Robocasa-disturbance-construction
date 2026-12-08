# From an official demonstration to an RPCL disturbance sample

The [November 21 export safeguards](export-contract-repair.md) add explicit
legacy-label validity, runtime outcome and clock provenance, and fail-closed
training-release checks. They have CPU regression evidence; historical frozen
Jobs retain their original code identities and are not silently upgraded.

RPCL investigates when a robot should request verification during execution. This dataset construction changes one task-relevant scene condition during a nominal demonstration and records the resulting execution. The research question is whether the model can recognize a relevant external change from its causal image, action and state history. An intervention can occur without causing failure, and a physically changed scene may only become visible later.

This guide reflects the read-only November 20, 2026 production review. The [evidence summary](../provenance/production-update-20261120.json) records source paths and SHA-256 hashes. Those absolute paths identify private evidence inside the laboratory container; they are not installation paths that a new reader must create. The [four walkthroughs](historical-rpcl-guide.md#worked-examples) provide executable commands for the archived examples.

The later [GPU handoff review](gpu-handoff.md) adds task-unique assignment constraints, current successful cases and two Static-only exports. Its reported Q9 assignment is newer than the draft roster below; the exported metadata also has unresolved binding defects. Use D2 ep88 for the recommended historical smoke test, and do not treat the four-example default queue as a new training cohort.

## 1. Establish source membership and split

Download the official **Composite Pretrain human** source using the family walkthrough. Resolve its registry entry and version, then retain the episode metadata, annotation vocabulary, Parquet, simulator states, model XML and source media identity. A folder name or an object-instance split alone does not establish official Pretrain membership. The repository's `verify_source` checks a reviewed catalog against the registry and file hashes; that catalog is a private reviewed input, not an automatic result of downloading data.

The internal **Pretrain24** collection is a particular task pool, not the complete official Pretrain release. The existing boundary-training pool uses 20 train and 4 validation environments. Disturbance roster proposals extend beyond that pool and need explicit split assignments. Keep every nominal parent and all its disturbance variants and derived windows in the same split. Preserve task-held-out assignments when making task-generalization claims. Target data remains outside training-data construction and model selection.

Older research-note sections contain Target demonstration commands, a historical 16-task annotation inventory and state-anchored injection examples. They document other stages of development. They do not override the current Pretrain training scope, continuous-prefix requirement or frozen family contracts. Do not substitute those commands for a walkthrough's frozen worker.

## 2. Admit a task/family pair

Choose the changed entity by its role in the active subtask:

| Family | Role being changed | Frozen example stage | Required family-specific evidence |
| --- | --- | --- | --- |
| D1 | Active manipulation target | `pick` | Native first target–gripper contact, certified lead margin, target identity and bound event state |
| D2 | Goal, receiving container or reference object | `place` | Intended receiver/reference, reviewed pose, support, clearance and visibility |
| D3 | Independent workspace obstruction | `place` | Obstacle identity, workspace relationship, geometry, support and visibility; no automatic future-collision claim |
| D4 | Task prerequisite or critical physical state | `pick` or `place` | Task-specific state predicate, approved source fidelity and local visibility scope |

The taxonomy comes from Stage B research notes §15–15.1. The stage restrictions above come from the narrower [frozen runtime policy](../runtime/rpcl_v2_policy.json). A successful cabinet-door D4 example does not authorize a general relaxation for other tasks. Retain the historical global state-L2 diagnostic alongside applicable task-aware fidelity and local ROI checks.

The new task-first process qualifies task/family pairs before bulk sampling. Its recorded sampling budget is **up to five distinct full parents per qualification target**. This is a recorded production bound, not a resource reservation for readers. A target in a plan grants no physical acceptance. The observed mode has bulk dispatch disabled.

The earlier November 20 roster audit distinguishes the following proposed roles. This historical table is not the final Q9 assignment: the later handoff assigns StackBowlsCabinet uniquely to D4 and identifies legacy tasks separately. See the [current handoff scope](gpu-handoff.md#current-roster-versus-historical-examples).

| Family | Tasks listed as proposed train in the audit | Proposed validation probe |
| --- | --- | --- |
| D1 | FoodCleanup, FreezeCookedFood, LoadDishwasher, RestockBowls, StackBowlsCabinet, StoreLeftoversInBowl | FreshProduceOrganization |
| D2 | BuildAppetizerPlate, DeliverStraw, MakeFruitBowl, PackIdenticalLunches, StoreLeftoversInBowl | SnackSorting |
| D3 | AlcoholServingPrep, CerealAndBowl, GatherCuttingTools, OrganizeCleaningSupplies, PlaceFoodInBowls | SortingCleanup |
| D4 | CandleCleanup, DryDrinkware, FoodCleanup, RestockBowls, ReturnWashingSupplies, StackBowlsCabinet | RestockPantry |

These are **26 active pairs across 22 tasks**, with 18 proposed train tasks and 4 proposed validation tasks. Four tasks extend beyond the original internal pool: CandleCleanup, DryDrinkware, PlaceFoodInBowls and RestockPantry. The audit found no task-level split conflicts in that roster, but did not validate every parent-derived split or physically revalidate the claimed fulls. Its protected existing validation task SweetSavoryToastSetup was absent from the roster; that absence does not permit reassignment.

A proposed roster, the runtime's admission registry, its quota file and an individual job describe different scopes. They were not identical in the observed snapshot. Inspect the hashed records before selecting a new pair; never copy this table into a scheduler as an admission list. Automatic task admission and the production dispatcher are not exported as runnable interfaces in this checkout.

## 3. Screen a parent and event

Use the [environment and parent inventory](select-parent.md) to inspect layout/style IDs and contiguous official manipulation spans. Use the family's walkthrough to download its example and check its event window. Resolve annotation IDs through `meta/tasks.jsonl`; require the columns actually used by the planner, including `annotation.human.subtask_stage`. An audit of other annotation fields alone does not prove planner compatibility.

Choose a window entirely within one valid subtask and eligible stage, excluding navigate/done. For the default planning window, event `t` yields frames `[t-8, t+9)`: 17 frames and 16 transitions. This derivative is larger than the model's `K=8` transitions / 9-frame causal input. The completion label's historical tail of 4 transitions describes supervision duration, not input length or disturbance onset.

For example, D2 StoreLeftoversInBowl episode 88 uses transition 190 inside the `place` span `[151, 275)`, producing frames `[182, 199)`. A temporal plan establishes that these bounds fit. It does not identify a safe bowl pose or certify the event's visibility. Event spacing and parent coverage must also be checked before freezing multiple candidates.

## 4. Certify a candidate and freeze the job

Inspect nominal media and simulator state to identify the target, receiver, obstacle or prerequisite. Prepare a candidate mutation, then collect applicable static geometry/support/visibility checks and a continuous replay prefix. D1 also requires its native-contact certificate; D4 requires its task-scoped fidelity and ROI contracts. Preserve rejected candidates and their failure reasons.

**Private archive access starts here** for exact example replay: obtain the selected family's frozen job, mutation and reviewed evidence, source catalog, wrapper and dependencies, model assets and matched Linux EGL runtime. D4 can additionally reference a separate source-policy receipt outside its family directory. Each family walkthrough lists these inputs. Only the selected family's archive tree is required; shared runtime and source dependencies remain necessary.

Freeze source and parent identity, split, event, mutation, contract versions/hashes, actual module paths and source hashes, seed, resource limits and attempt identity. Preserve the configuration fingerprint separately from the physical-content fingerprint. Different seeds can reproduce the same physical scenario. Use a fresh attempt output directory; never overwrite an earlier attempt to make it pass.

## 5. Replay a genuine full in isolation

Follow the selected walkthrough's container build and `integration/run_container.py replay-config.json --family Dn` commands. The launcher prepares the selected frozen job and invokes the installed `rpcl-run queue`. Configure read-only source/archive mounts and a fresh writable output. Historical absolute container destinations preserve existing frozen path/hash bindings; host paths are configurable. The archived base image and matched simulator/model inputs are still required. Public-only environment reconstruction remains unverified.

A genuine full retains execution from the beginning through the end, including the actual intervention and subsequent dynamics. A prefix or event crop cannot replace it, and an official suffix must not be spliced onto a disturbed segment. Check the selected worker's actual replay strategy and import paths; the older state-anchored script described in research notes is a different execution path.

The repository queue records five artifact stages: **rollout → telemetry → window → video → pending archive**. It retains failures and uses a SQLite ledger for restart reconciliation. A new empty-ledger replay of the four archived examples has [prior execution evidence](../provenance/fresh-ledger-queue.json); [single-family replay evidence](../provenance/single-family-queue.json) covers the reduced archive mounts. This documentation update did not rerun simulation or validate the new production task pool. Reserve GPU resources explicitly before any new simulation.

## 6. Verify completion, content and media

Read the actual output paths from the ledger. Recheck a full with:

```sh
rpcl-validate-full --evidence-only "$FULL"
```

Set `FULL` to the generated full HDF5 path. Structural validation checks the recorded schema/alignment; inspect the journal, native-substep intervention readbacks, geometry/contact/support evidence and rendered video under the applicable physical contract as well. Retain frame-level RGB/state and transition-level action/labels, native timing, camera identity, source video hash, source-to-rendered frame mapping and preprocessing. Equal frame counts do not prove that rendered RGB is resized official video.

Deduplicate both configuration and realized physical content. A new HDF5/MP4 SHA alone does not establish a new physical scenario. Keep parent and task coverage separate from counts of attempts and candidate configurations. The current production quota measures unique engineering fulls after independent readback and physical-content deduplication; it is not a training-label count.

`PENDING_ARCHIVE` is the repository queue's engineering endpoint. It is distinct from a published production engineering full and from dataset acceptance. See [the current status](production-status.md) for the operational monitor's separate counters.

## 7. Review evidence and assign supervision

Keep intervention time, realized physical effect, visible onset, failure onset, Physical Inconsistency, Verification labels and human physical QA separate. Preserve `UNKNOWN` explicitly; missing evidence is not a verified negative. The frozen policy retains legacy generator intervals for historical replay. Those fixed intervals are not evidence-based onset labels and must not silently become new training ground truth.

The nominal parent provides a comparison under the same task and scene. A training hard negative additionally requires the approved task/stage/time pairing and evidence that the relevant condition holds. Merely including a pair field or an unannotated nominal window does not validate that pair. Export-ready nominal/hard-negative labels and evidence-based disturbance/failure onset supervision remain incomplete in the observed monitor: all families had zero label-eligible and zero dataset-accepted samples.

SwanLab is an optional operational adapter. Cloud access or an existing dashboard session is not a prerequisite for local generation or structural validation. This repository update changes no production scheduling or monitoring configuration.

## Reproducibility boundary

| Starting point | Evidence-supported scope |
| --- | --- |
| Official data and this checkout | Source inspection and annotation-based temporal screening, when required columns and vocabulary are available |
| Existing full HDF5 and analysis installation | Structural readback and alignment checks |
| Selected family archive plus matched Linux EGL inputs | Prior verified frozen-example full and artifact-queue execution |
| New task/parent using only public inputs | Physical candidate certification, portable public-only simulator provisioning and end-to-end acceptance remain incomplete |
| Latest task-first production roster | Requirements documented here; dispatcher not packaged or replayed by this update |

The evidence supports archived example process reproduction in the matched environment. It does not establish cross-machine bitwise-identical HDF5/MP4, full public clean-room generation, or training-ready labels for the new roster.
