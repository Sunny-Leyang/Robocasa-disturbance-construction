"""D4 StackCans: deterministic event-window generation from saved FK.

StackCans Parquet has no per-frame subtask columns (QUAL_REPORT.v3), so
spans must come from the official StackCansLabeler on saved-state FK
(annotate_stack_saved_fk_v1), never invented from episode length.
Precondition screen reuses taskfirst/stackcans.py exactly: >=2 cans,
base supported, tilt <= 15 deg, pick clearance >= 0.02 m, pick supported.
The D4 intervention predicate is task-specific and NOT frozen in the
local evidence (only an ep75 door-sweep note exists); this module fails
closed with REQUIRES_TASK_SPECIFIC_PREDICATE instead of inventing one.
Supply `predicate(parent, event) -> intervention dict | None` from the
approved contract to enable emission.
"""
from __future__ import annotations
import numpy as np
from .core import legal_events, plan, fingerprint, Reject

TASK, FAMILY = "StackCans", "D4"
MAX_TILT_DEG, MIN_CLEARANCE_M = 15.0, 0.02


def static_recipe(parent):
    r = []
    if parent.get("n_cans", 0) < 2:
        r.append("STACK_REQUIRES_AT_LEAST_2_CANS")
    if not parent.get("base_can_supported"):
        r.append("BASE_CAN_UNSUPPORTED")
    if parent.get("base_can_tilt_deg", 999.0) > MAX_TILT_DEG:
        r.append("BASE_CAN_TILTED")
    if parent.get("pick_can_clearance_m", 0.0) < MIN_CLEARANCE_M:
        r.append("PICK_CAN_APPROACH_BLOCKED")
    if parent.get("pick_can_supported") is not True:
        r.append("PICK_CAN_UNSUPPORTED")
    return r


def generate(parent, predicate=None, exhausted_fingerprints=frozenset(), max_per_parent=None):
    rej = Reject()
    for reason in static_recipe(parent):
        rej.add(parent["episode"], None, reason)
    if rej.rows:
        return [], rej
    if predicate is None:
        rej.add(parent["episode"], None, "REQUIRES_TASK_SPECIFIC_PREDICATE")
        return [], rej
    stages, names, subtasks = parent["stages"], parent["names"], parent["subtasks"]
    events, _ = legal_events(stages, names, subtasks, FAMILY)
    scored = []
    for e in events:
        iv = predicate(parent, e)
        if iv is None:
            rej.add(parent["episode"], e, "PREDICATE_NOT_SATISFIED"); continue
        scored.append((parent.get("base_can_tilt_deg", 0.0),
                       -parent.get("pick_can_clearance_m", 0.0), e, iv))
    scored.sort(key=lambda r: (r[0], r[1], r[2]))
    out = []
    for _, _, e, iv in scored:
        fp = fingerprint(FAMILY, TASK, parent["parent_source_id"], e,
                         parent.get("door_body", "stack_precondition"), iv, parent["source_files"])
        if fp in exhausted_fingerprints:
            rej.add(parent["episode"], e, "EXHAUSTED_FINGERPRINT_SKIPPED", fp[:12]); continue
        out.append({"family": FAMILY, "task": TASK, "episode": parent["episode"],
                    "parent_source_id": parent["parent_source_id"], "event": e,
                    "plan": plan(FAMILY, stages, names, subtasks, e),
                    "proposal_fingerprint": fp, "candidate_intervention": iv,
                    "validation_status": "NEEDS_STATIC_MESH_VALIDATION"})
        if max_per_parent and len(out) >= max_per_parent:
            break
    return out, rej
