# Codex integration handoff — CPU deterministic candidate search v1

Version: `rpcl-cpu-candidate-search/1` · Isolated dir: `cpu_candidate_search_v1/`
inside `rpcl-stageb-dev-20261124` (HPC: copy into robocasa365 env, same relative path).
No Supervisor/Broker/Ledger/GPU files were modified; no GPU job was dispatched.

## What Codex integrates
Call per CPU-Supplier tick (existing Q9-guarded `ResidentPort.enqueue` stays yours):

```python
from cpu_candidate_search_v1 import generate_all
result = generate_all(parents_by_task, exhausted_fingerprints=historical_fps,
                      stackcans_predicate=None, max_per_parent=8)
for c in result["candidates"]:  # NEEDS_STATIC_MESH_VALIDATION only
    enqueue(...)  # existing Q9 guard, unchanged thresholds downstream
```

`parents_by_task`: `{task: [parent, ...]}` with previously verified
native-state/role inputs only — `episode, parent_source_id, source_files,
stages, names, subtasks, languages` plus per-task geometry (`eef`,
`anchor_bbox`, `obstacle_bbox`, `support_bbox_xy`, `other_bboxes` for D3;
`door_angle, door_joint/access_joint, door_aabb_at(angle)->(min,max),
held_bboxes, source_joint_verified` for D4-Washing; labeler spans +
can recipe fields for StackCans). `door_aabb_at` is built by your saved-FK
adapter (`annotate_stack_saved_fk_v1` pattern), not serialized.

## Improvements (exhausted searches not repeated)
| Task | Old behaviour | v1 |
|---|---|---|
| AlcoholServingPrep D3 | `sample_events(near,12)`, earliest frozen | exhaustive legal near events, (dist,event) order; 81-offset grid totally ordered by support margin/gap; exhausted fps skipped (seen 52/53/93/98) |
| ReturnWashingSupplies D4 | `min(candidates, key=frame)` | all legal events swept (65 samples), ranked by clearance; half-angle `start*0.5` exact |
| StackCans D4 | spans missing in Parquet, recipe unwritten | labeler-span input required; `taskfirst/stackcans` recipe verbatim; no predicate -> fail closed |

Thresholds unchanged: window 8/8 in one subtask, D3 place-only, near 0.30 m,
gaps/support >= 0.025 m, sweep >= 65, StackCans tilt 15 deg / clearance 0.02 m.
Known non-CPU blockers remain: Prefix `OPEN_LOOP_EVENT_STATE_DRIFT`
(source_state_l2 <= 0.09) and mesh/visibility Static — v1 does not claim them.

## Verify
`python3 -m unittest discover -s cpu_candidate_search_v1/tests` — 13 tests.
Rejection stats shape: `result["rejection_statistics"]["by_reason_total"]`;
demo on synthetic fixtures in `REJECTION_STATS.v1.json` (not production counts).

## Deployment record (2026-11-29, robocasa365)
- v9 runtime: `.../runtime/operator_reconcile_gpu0_live_v9_muse_search/` (copy of v8; v8 untouched, rollback = its operator_control start + activation_backup/ACTIVE_RELEASE.before.json).
- Delegate repointed to `supplier_successor.py` (original delegate tick first, then Muse tick); config sha `36ac61b8...` at first activation, rebound on preparer-path fixes.
- Verified: 13/13 tests in container, supervisor preflight PASS, first Muse tick froze ReturnWashingSupplies ep19/e524 as new READY_STATIC (pooled untried: Alcohol 123, Washing 218); buffers then QUALITY_BUFFER_FULL (4/4). Supervisor pid 383, SwanLab running.
- StackCans: 3 verified FK Parents integrated; predicate gate remains closed (no FK can-geometry inputs frozen) — rejections persisted in muse_candidate_search_v1/STATE.v1.json.
- Val route / frame admission: untouched, continue independently as instructed.
