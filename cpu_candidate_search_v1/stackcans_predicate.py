"""StackCans D4 access-relation predicate, derived from existing inputs only.

Derivation (no new definition): official StackCansLabeler states four cans
sit in the OPEN cabinet and the cabinet stays open; the first pick language
is 'pick up a can in the open cabinet'. D4 family semantics (frozen
rpcl-d4-directed-close/1.0, as in ReturnWashingSupplies) = close the access
door toward zero to half its opening. Predicate therefore requires:
  pick segment with that language, all cans inside one cabinet reg box,
  that cabinet's door fully open (|angle| >= 1.4 rad, near its limit),
  can recipe (taskfirst/stackcans thresholds), and a 65-sample sweep whose
  AABB clearance to the accessed can and EEF stays >= 0.025 m.
The intervention picks the safer door deterministically (clearance, side).
"""
from __future__ import annotations
import numpy as np

OPEN_MIN_RAD = 1.4
MIN_GAP_M = 0.025


def access_predicate(parent, event):
    """parent: FK-derived fields (see hpc/stackcans_builder.py)."""
    seg = parent["pick_segment"]
    if seg["stage"] != "pick" or "in the open cabinet" not in seg["language"]:
        return None
    if not parent.get("cans_inside_cabinet"):
        return None
    best = None
    for door in parent["doors"]:
        if abs(door["start_angle_rad"]) < OPEN_MIN_RAD:
            continue
        if door["sweep_min_gap_m"] < MIN_GAP_M or door["new_penetrations"]:
            continue
        key = (-door["sweep_min_gap_m"], door["side"], door["joint"])
        if best is None or key < best[0]:
            best = (key, door)
    if best is None:
        return None
    door = best[1]
    return {"joint": door["joint"], "side": door["side"],
            "semantic": "closing_toward_zero",
            "start_angle_rad": door["start_angle_rad"],
            "target_angle_rad": door["start_angle_rad"] * 0.5,
            "contract_version_required": "rpcl-d4-directed-close/1.0",
            "fraction_of_original_opening_remaining": 0.5}
