# RPCL autonomous-service checkpoint

Checkpoint: 2026-11-26T03:08:04.874375+00:00 / 2026-11-25T22:08:04.874375-05:00.

The existing HPC Supervisor/operator pipeline has been upgraded to an LLM-free, detached autonomous service. **Sustained autonomous GPU production is NOT yet accepted: the original global disk HOLD is active.** This turn generated no new physical trajectories and claims no new Full PASS.

Verified implementation and operational results:

- Reused the same candidate database, Supervisor/controller locks, original GPU0 Broker, scientific validators, approved branching contract and canonical Ledger. No second production system, GPU3 run, container/GPU reset or training launch.
- Added before-start-only resource retry (bound finished receipt, zero physical attempts, exact identity/hash, 60/120/240-second backoff and three-retry ceiling), preserved each lease, and excluded already-started partials from automatic retry.
- Prevented native/external duplicate candidate claims and failed-Parent redispatch. Preserved ordinary rejection caching, bounded refill and Task-first selection; reconnected only original already-qualified native routes. LoadFridgeFifo remains explicitly blocked. Unknown/unauthorized recipes and missing Val interfaces are not automatically approved.
- Isolated per-candidate preflight failures; quarantined an old unbound dispatch intent instead of pretending it executed. CPU ticks use one bounded main stage, authenticated CPU descendant cleanup and explicit error status.
- Routed Full/media/independent Readback/publication through the existing lifecycle. Status counts successful injections from canonical, explicitly confirmed injection events, separately from engineering Full, Readback, acceptance, PI and eligibility.
- HPC full regression: **109 tests PASS**, plus the original configuration/resident/pin preflight PASS. The first staged suite retained three legacy fixture/whole-workflow-immutability errors; its historical artifacts were preserved. The successor restored exact pinned-source fixtures and verifies only the explicitly reviewed operational deltas, keeping original core GPU launch and scientific code intact. No physical acceptance criterion was relaxed.
- Real start/status/graceful-stop/resume and duplicate-start checks PASS. In a new SSH connection the only Supervisor had parent PID1, its own session and null stdin, and completed **16 automatic metadata CPU ticks** after startup. This proves session independence and live operation, not a new GPU production loop. Host/container reboot recovery was not tested.

Current measured state:

| Dimension | Observed result |
|---|---|
| Production phase | GLOBAL_RESOURCE_HOLD; GPU0 dispatch armed but no Worker dispatched |
| Ready buffer | 4 Static candidates; no new completed sample this turn |
| Canonical index | 170 rows, unchanged by upgrade |
| Confirmed injection lower bounds | D1=3, D2=4, D3=0, D4=0; 163 historical rows remain unknown for injection accounting |
| Indexed engineering Full / recorded independent Readback | D1=77, D2=56, D3=29, D4=8; not historical injection totals |
| Q9 indexed engineering coverage | 16/24; ownership and splits unchanged |
| Last-hour actual successful injections / publication jobs | 0 / 0 |
| New accepted / PI-positive / training-eligible increments | 0 / 0 / 0 |
| Disturbance Stage B training | Not started by this service |

At the last command check, free persistent storage was approximately159.6GB, below the unchanged227.6GB admission floor (200GiB reserve +12GiB attempt budget). Original HOLD files and all index rows were preserved. The user deferred expansion/cleanup; no threshold change or permission to clear HOLD is inferred. The service remains alive and fail-closed. Heavy candidate preparation and new GPU completion are blocked by this genuine global resource condition.

The complete autonomous prepare→dispatch→new Full→independent Readback→publish→advance demonstration is **NOT_DEMONSTRATED_RESOURCE_HOLD**. Operational fixture tests are not physical production evidence. Existing approved ready routes may continue after legitimate resource recovery; missing Task-specific/Val Full adapters and Source-admission requirements still need one-time engineering/authorization where applicable. This release does not claim it can already complete all24 Tasks unattended.

The four deployed commands and recovery limitations are documented in `autonomous_service_v1/OPERATIONS.zh.md`. All commands use the existing `rpcl_pipeline` entry point. `resume` archives only its own operator STOP and never clears resource HOLD.

Lightweight sanitized status is generated automatically without an LLM. An optional deterministic single-file Git synchronizer is implemented, restricted to the approved private project/development branch, with fast-forward-only updates and no raw data upload. HPC has no verified authenticated Git checkout, so remote status sync remains NOT_CONFIGURED; provisioning that once is an operator task. No credentials were copied from the ChatGPT/Codex connection. This checkpoint/code synchronization is a one-time connected-tool operation, not evidence of HPC-native automatic GitHub authentication.

Targets remain600 successful injections per Family,2400 total,24 globally unique Q9 Tasks, five Train +one Val per Family; StackBowlsCabinet onlyD4. No scientific protocol,0.09 threshold, frozen Source/event/action, quality gate, human decision or label was changed.

---

## Preserved prior production checkpoint

# RPCL Stage B verified production progress

Checkpoint: 2026-11-25 04:57 UTC / 2026-11-24 23:57 America/New_York. Live HPC evidence takes precedence over this checkpoint.

Targets remain 600 successful injections per Family, 2,400 total, with 24 globally unique official Q9 Tasks (5 Train + 1 Val per Family). StackBowlsCabinet belongs exclusively to D4. New disturbance-data Stage B training has not started. Existing training workloads are untouched.

## Real production results

Six additional distinct Parents completed genuine GPU0 Source-State Branch Full and independent Readback in this recovery session: PackIdenticalLunches ep47/E940, ep63/E201, ep84/E208; RestockBowls ep33/E509, ep101/E499, ep95/E740. Pack ep6/E204 is the earlier verified reference and was not rerun.

| Family / Task | Parent / event | Full frames | Maximum local nominal L2 | Canonical publication at checkpoint |
|---|---|---:|---:|---|
| D2 PackIdenticalLunches | ep6/E204 | 1327 | 0.0469109589 | PASS, earlier reference |
| D2 PackIdenticalLunches | ep47/E940 | 1478 | 0.0121812021 | PASS |
| D2 PackIdenticalLunches | ep63/E201 | 1461 | 0.0134611060 | PASS |
| D2 PackIdenticalLunches | ep84/E208 | 1455 | 0.0179937064 | PASS |
| D1 RestockBowls | ep33/E509 | 1286 | 0.0001035296 | PASS |
| D1 RestockBowls | ep101/E499 | 1291 | 0.0002031737 | PASS |
| D1 RestockBowls | ep95/E740 | 1340 | 0.0032800920 | PASS; original guarded publication and independent SQL/hash check |

All retain the unchanged 0.09 gate, original actions and frozen events, explicit recorded-Source-prefix / simulated-suffix provenance, seam exclusion, native256 media and canonical letterbox geometry. No legacy historical Replay PASS is granted by branching.

The six new Full lease wall times were 630.18, 709.65, 687.67, 659.71, 557.86 and 657.33 seconds: about 10.84 minutes per Full, or 5.54 Full/hour for these bounded stage executions. This excludes screening, publication holds and recovery time; it is not sustained end-to-end throughput.

Recovery-verified actual injection and Full/Readback lower bounds, including the prior Pack6 reference: D1=3, D2=4, D3=0, D4=0. Canonical successful-injection events at this checkpoint: D1=3, D2=4, D3=0, D4=0. ep95 is now PUBLISHED; its unique Full and injection SQL events were independently read back. The canonical index contains 170 rows; the previous 169 rows are unchanged. The 163 older index rows are preserved and do not establish historical successful-injection totals. Historical injection totals remain UNKNOWN, not zero and not their engineering Full counts.

Accepted-set increment = 0; PI-positive increment = 0; training-eligible increment = 0. PI/onset labels remain UNKNOWN, and human review remains pending.

## Task-first coverage and actual supply

RestockBowls obtained a genuine new first engineering Full, canonical publication and versioned Source/Task admission receipt. Its complete 105-Parent official Source annotations and Q9 Train membership were checked. Current Q9 Train indexed coverage rose from 15/20 to 16/20; historical indexed coverage does not certify every old sample against the current contract. Four Val Tasks are not newly confirmed here.

The original Supervisor CPU supply thread actually discovered and queued new Static candidates, reconciled completed Static results, independently checked continuity, froze Restock ep95 and enqueued its Full without a second GPU scheduler. ep95 then completed the real Full/Readback stage. Ready buffers are bounded; legitimate failures remain rejected.

AlcoholServingPrep ep69/E1835 passed real Static and a new bounded CPU continuity check (maximum L2 0.0646461087). Its 101 official Parent annotations and Q9 Train membership passed read-only qualification. An isolated D3 branch Full interface, exact task-critical/distractor role binding and original physical predicates passed 16 implementation regressions and the unchanged original Broker preflight. The Full actually ran on the original GPU0 admission chain, then the unchanged disk gate stopped it after 523.33 seconds. It remains an incomplete partial, with no observed injection, Full PASS, Readback PASS or production credit. Its nominal local continuity passed, but that is not a full physical result. The preparation interface incorrectly bound the D3 output into the D1 namespace; the frozen job and partial are preserved as failed evidence, not exported as a completed D3 sample. Source-only qualification is not a Task Full, dataset acceptance, or training eligibility.

Alcohol ep23 retains its support/visibility rejection. ep16/75 were not repeated. New ep17/85 Static failures are preserved. ReturnWashingSupplies ep17/70/5/83 retain their actual physical rejections.

## Confirmed blockers repaired

- Removed stale READY_STATIC buffer accounting by binding actual completed leases and results; the original CPU discovery then produced new Parents.
- Added a nearest legal gripper command initialization without clipping or modifying recorded physical qpos, time, or actions; it never claims recorded controller history.
- Restored quota-governed Task-first fallback and exact Static refill for covered qualified Tasks when missing Tasks have no eligible candidate. Six scheduling regressions passed.
- Registered Restock official Source permission through an immutable monotonic quota successor, original boundary/physical locks and real Full evidence. Targets, other policy fields and historical index rows are preserved.
- Fixed publication import shadowing, historical snapshot collisions, exact QA/annotation filename compatibility and an automatic-publication variable-scope defect. The scope repair has three regression tests and was confirmed by real ep95 guarded publication and independent SQL/hash readback.
- Corrected measured ReturnWashingSupplies visibility failures being classified as global code failures. All 51 relevant original/new classifier tests and the two real failed receipts passed; failed candidates were not promoted.

## Current operational recovery

Two real disk-budget interruptions occurred. Alcohol ep63 Static has no result and remains UNKNOWN / blocked reconciliation. Alcohol ep69 Full was stopped before any injection was recorded; its partial and journal are preserved. The original 200 GiB reserve and 12 GiB attempt budget were not changed. Shared free space dropped to 227,002,478,592 bytes during the latter attempt, below the required 227,633,266,688 bytes. It later recovered to about 232.9 GB, leaving only about 5.2 GB above that admission floor. The cause of shared-space fluctuations is not established; no unrelated data was deleted or relocated.

After checking the interrupted attempt, exact mount identity, ten fresh measurements, and an fsynced persistent write/readback, the exact disk-owned marker was preserved and cleared under the original locks. The unchanged idle RPCL Dispatcher was reloaded to clear its in-memory DRAIN latch. A first CPU-only reload wrapper rejected an already-reaped Supervisor PID; the corrected wrapper accepts an absent or correctly identified zombie process. That failed wrapper was preserved, and neither the container nor GPUs nor existing training were reset.

This restored the original publication boundary. Restock ep95 was committed once through the original guarded publisher, bound to native media/origin, and marked PUBLISHED. An independent hash/SQL readback verified its Full, Readback, successful-injection event and the unchanged preceding 169 index rows. No GPU replay was used for publication recovery.

The Family/output defect now has six local and six HPC regression tests, including the real Alcohol D3-to-D1 error, cross-Family paths, traversal, symlink escape, and mismatched identities. The full original Broker chain with the new outer guard rejects the actual frozen erroneous job before physical execution. Its original gates remain in place. The corrected namespace guard is registered in the versioned configuration, which passed the original CPU preflight. The Alcohol builder derivative is still preparation-only; its full end-to-end recovery is not claimed.

The same single-owner Supervisor is now running in CPU-only preparation mode. GPU dispatch and bulk dispatch are disabled while persistent storage headroom is unresolved. The bounded buffer has four actual READY Static candidates: Restock ep7/29 and ReturnWashingSupplies ep66/85. These are candidates, not successful trajectories. The latest CPU tick reports WAIT_STATIC_PASSED_NEW_PARENT. A bounded CPU precheck of the two queued Restock Parents then passed: ep29/E766 maximum L2 0.0002513013438129096; ep7/E842 maximum L2 0.00016324424726237604. Independent readback compared all 17 states of each check to its official source NPZ, recomputed the errors, checked timestamps, control bounds and the recorded official subtask span. Neither Static nor Full was granted, and canonical candidate states and production counts were unchanged. An initial auxiliary entry failed before simulation due to a missing orchestration import path; its corrected version executed the two bounded checks, and the failed entry remains preserved. Sustained GPU production has not been re-established; additional reliable storage allocation is needed before committing more long Full attempts.

Current Q9 indexed engineering coverage is 16/24 (16 Train, no indexed Val): missing LoadFridgeFifo, FreshProduceOrganization, SnackSorting, AlcoholServingPrep, SortingCleanup, ReturnWashingSupplies, StackCans and RestockPantry. This is indexed engineering coverage, not a blanket current-contract certification of historical samples.

The immediate next stage is to finish the corrected Alcohol route under a new frozen attempt identity and D3 path when stable storage admission permits; preserve the interrupted attempt and require all original physical, Full, independent Readback, source admission and Ledger gates. Existing qualified Tasks may continue within quotas, and uncovered Tasks retain scheduling priority. Production, acceptance, labeling and final training admission remain incomplete.

Only portable engineering code and lightweight progress are synchronized to the private development branch. Raw datasets, videos, checkpoints, production databases, credentials and sensitive infrastructure details are excluded.
