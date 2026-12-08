# RPCL Stage B progress

## 2026-12-08 · EVERT v2 reproducibility

The [method and reproduction guide](README.md) identifies the generator, source prerequisites and supervision target. The [dated manifest recount](docs/evert-v2/production-record.md) covers 2,358 sequences. The December 8 live check could not resolve the research host.

Last verified source status: **2026-11-24T12:06:57-05:00 (EST)**. Collected read-only at `2026-11-24T17:14:41.021929+00:00`. This is a dated observation, not a live dashboard. Source hashes and exact metric scope: [HPC observation](provenance/hpc-status-20261124.json).

## Development and deployment identity

- Active development branch: `dev/stageb-production`; resolve its current commit with `git rev-parse HEAD` and compare the remote branch ref. The progress/documentation commit itself is identified by Git, avoiding a self-referential embedded commit SHA.
- Latest validated development engineering commit: `f6d2a6f0e88815fa80e0ee13fcafcf33ddc8fd8d` (branch provenance/seam guard and isolated GPU-access diagnosis; not deployed to HPC).
- Imported engineering history tip: `51755caf840188820029b60e55bc9a386388cbb9`, mapped from original `8fe00e8a6335fe5410a735d01744524d5e41a19c`. [Complete mapping and exclusions](provenance/history-export-20261124.json).
- HPC deployed Git commit: **UNKNOWN**. It is a mixed file deployment, not a verified Git checkout. All 189 configured component files matched their recorded pins at observation time; the JSON lists matches with local source where available. The deployed branch-restore helper matches the imported source bytes. This does not establish deployment of the whole development branch.
- Existing `release/rpcl-analysis` remains preserved. GitHub synchronization is separate from HPC deployment.

## Targets and independent metrics

Current target: **600 successful injections per family; 2,400 total; 24 unique Q9 tasks**. The prepared historical 800-target config remains inactive and does not replace this objective.

| Family | Verified successful injections / target | Reported engineering Full PASS | Q9 Train fulls reported | Human QA passes reported | Label-eligible reported | Dataset-accepted reported |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| D1 | UNKNOWN / 600 | 74 | 27 | 1 | 0 | 0 |
| D2 | UNKNOWN / 600 | 52 | 52 | 4 | 0 | 0 |
| D3 | UNKNOWN / 600 | 29 | 19 | 1 | 0 | 0 |
| D4 | UNKNOWN / 600 | 8 | 8 | 1 | 0 | 0 |

The reported engineering full total is **163**; Q9 Train accounts for **106**, formal Q9 Val for **0**. Legacy valid (54), Val probes (10) and other scope categories remain separate; they are not extra accepted training samples. The monitor reports no label-eligible or dataset-accepted samples. Accepted-set evidence and training eligibility must not be inferred from a production index or engineering completion.

**Successful-injection aggregate: UNKNOWN. Independent Readback aggregate: UNKNOWN.** This observation did not reconcile every intervention receipt or reopen all 163 fulls. Existing individual independent readback receipts and the short CPU injection probe do not justify replacing these aggregate UNKNOWN values with engineering-full totals. The new Full / accepted / eligible increments from the Source-State Branch diagnostic are all zero.

## Current Q9 task ownership and coverage

Formal coverage is **15/24**: 15 Train tasks and 0 Val tasks, with targets of five Train and one Val task per family. The runtime assignment snapshot below has 24 unique tasks; its own `remote_current_document_verified` flag is false, which remains an evidence limitation.

| Family | Train assignments (✓ = reported formally admitted task) | Val assignment | Formal Train coverage | Formal Val coverage |
| --- | --- | --- | ---: | ---: |
| D1 | FoodCleanup ✓, FreezeCookedFood ✓, LoadDishwasher ✓, LoadFridgeFifo, RestockBowls | FreshProduceOrganization | 3/5 | 0/1 |
| D2 | BuildAppetizerPlate ✓, DeliverStraw ✓, MakeFruitBowl ✓, PackIdenticalLunches ✓, StoreLeftoversInBowl ✓ | SnackSorting | 5/5 | 0/1 |
| D3 | AlcoholServingPrep, CerealAndBowl ✓, GatherCuttingTools ✓, OrganizeCleaningSupplies ✓, PlaceFoodInBowls ✓ | SortingCleanup | 4/5 | 0/1 |
| D4 | CandleCleanup ✓, DryDrinkware ✓, ReturnWashingSupplies, StackBowlsCabinet ✓, StackCans | RestockPantry | 3/5 | 0/1 |

Keep nominal parents and all derived variants/windows in the assigned split; exclude Target from training-data construction. A validation probe is not formal validation admission. No Stage B training starts from this incomplete dataset or from legacy fixed positive intervals.

## Current blockers

- GPU0/device-control opens returned EPERM in the production container during this observation. A later isolated standard-runtime NVML probe passed, but no matched EGL/CUDA executor or broker adaptation was validated. No authenticated active GPU lease was reported. Preserve existing processes, locks and resource policy; recovery must not bypass device restrictions or restart production.
- Source-State Branching remains an isolated experiment. Its versioned production amendment is explicitly DRAFT, with continuity acceptance, full/suffix provenance, seam/loader handling and task-specific physical gates still unresolved. The existing unperturbed-prefix requirement and 0.09 legacy gate remain unchanged.
- Some replay candidates fail source fidelity. Exact initial time/qpos/qvel does not establish correct continuation or restored controller history.
- The deployment has code/reconciliation blockers; regular bulk dispatch remains paused. Formal task coverage, labels, masks, pairing and final training-release acceptance remain incomplete.

## Latest completed milestone

After the initial verified GitHub synchronization, seven new Source-State Branch provenance regressions were added; together with the four restore tests, all 11 passed. The helper rejects mixed official-reference/simulated windows without granting full, labels or release. A temporary standard NVIDIA-runtime container queried GPU0 NVML successfully and was confirmed removed, with production still running at its unchanged start time. This is device-access diagnosis, not CUDA/EGL/full validation. See the [branch continuation](docs/source-state-branch.md) and [follow-up receipt](provenance/branch-engineering-followup-20261124.json).

The isolated checkout now installs its pinned Q9 guard and native/media v3 dependencies without laboratory-relative paths. Local runtime (115 tests, one skipped), workflow (34), branch restoration (4), replay fidelity (8), production-first (11) and recovery identity (11) suites passed. The 29-test CPU analysis/media suite passed on HPC in an isolated copied-source directory; locally its ffprobe-dependent test remains blocked by the missing executable. These are regression results, not new physical fulls. See [validation](provenance/development-validation-20261124.json) and [CPU media evidence](provenance/hpc-cpu-regression-20261124.json).

Original commit `8fe00e8` preserves an isolated Source-State Branch experiment: exact event-state restore, explicit current-pose controller reinitialization, short nominal comparisons and one real CPU displacement probe with independent diagnostic readback. Its scope is 16 transitions, not a genuine full. The PackIdenticalLunches parent passed the short unchanged source comparison in the recorded experiment; two other parents did not. Preserve all outcomes and the draft contract in `diagnostics/source_state_branch_v1/`.

## Next actionable milestone

The isolated seam/window helper is now verified; next integrate it with actual schema/loader provenance and obtain measurable continuity evidence. In parallel, diagnose authorized GPU recovery without modifying live production. A first new production full requires actual resource access and broker admission plus an applicable approved execution-mode contract; an experimental suffix cannot be registered as an original full. Follow with the original independent reader, physical-content deduplication and separate acceptance dimensions. Do not reschedule failed physics merely to manufacture a passing result.

For ongoing commits/tests/pushes and deployment records, see [development workflow](docs/development-workflow.md). Experimental code stays on this development branch and is not automatically merged into release.
