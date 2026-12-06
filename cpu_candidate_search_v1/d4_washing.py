"""D4 ReturnWashingSupplies: deterministic door-close proposal generation.

Approved semantics (prepare_washing_static_source_v2.verify_role, unchanged):
  place PickPlaceSinkToCabinet, language 'place ... in the cabinet';
  joint == verified access_joint, semantic closing_toward_zero,
  target == start * 0.5 exactly; gaps >= 0.025 m; sweep >= 65 samples.
Improvement: the v5 driver froze only min(candidates, key=frame) (earliest
event). Here every legal event is swept (65 AABB samples) and ranked by
conservative clearance, so a later, safer event is no longer invisible.
Single-door variants require d4_source_joint_binding_v2 verification;
an unverified joint fails closed, it is never renamed or substituted.
"""
from __future__ import annotations
import numpy as np
from .core import legal_events, plan, fingerprint, Reject
from .geometry import aabb_gap, MIN_GAP_M

TASK, FAMILY = "ReturnWashingSupplies", "D4"
SWEEP_SAMPLES = 65


def sweep_positions(start, target, door_aabb_at):
    """door_aabb_at(angle)->(min,max); 65 samples like the frozen gate."""
    return [door_aabb_at(a) for a in np.linspace(start, target, SWEEP_SAMPLES)]


def generate(parent, exhausted_fingerprints=frozenset(), max_per_parent=None):
    rej = Reject()
    stages, names, subtasks = parent["stages"], parent["names"], parent["subtasks"]
    langs = parent["languages"]
    if not parent.get("source_joint_verified"):
        rej.add(parent["episode"], None, "D4_UNVERIFIED_SINGLE_DOOR_VARIANT")
        return [], rej
    events, _ = legal_events(stages, names, subtasks, FAMILY)
    scored = []
    for e in events:
        lang = " ".join(str(langs[e]).lower().split())
        if names[e] != "PickPlaceSinkToCabinet" or not (lang.startswith("place ") and lang.endswith("in the cabinet")):
            rej.add(parent["episode"], e, "WASHING_OFFICIAL_PLACE_ROLE"); continue
        start = float(parent["door_angle"][e])
        target = start * 0.5  # frozen half-angle; no other fraction is eligible
        if parent["door_joint"] != parent["access_joint"]:
            rej.add(parent["episode"], e, "WASHING_DOOR_INTERVENTION"); continue
        poses = sweep_positions(start, target, parent["door_aabb_at"])
        held = [(np.asarray(lo, float), np.asarray(hi, float)) for lo, hi in parent["held_bboxes"]]
        clearance = min(aabb_gap(p[0], p[1], lo, hi) for p in poses for lo, hi in held) if held else 1e9
        pen = any(aabb_gap(p[0], p[1], lo, hi) <= 0.0 for p in poses for lo, hi in held)
        if pen or clearance < MIN_GAP_M:
            rej.add(parent["episode"], e, "WASHING_EXISTING_SWEEP_SAFETY", round(float(clearance), 6)); continue
        scored.append((-clearance, e, start, target, clearance))
    scored.sort()  # safest first, then earliest: deterministic total order
    out = []
    for _, e, start, target, clearance in scored:
        intervention = {"joint": parent["door_joint"], "side": parent["door_side"],
                        "semantic": "closing_toward_zero",
                        "start_angle_rad": start, "target_angle_rad": target}
        fp = fingerprint(FAMILY, TASK, parent["parent_source_id"], e,
                         parent["door_body"], intervention, parent["source_files"])
        if fp in exhausted_fingerprints:
            rej.add(parent["episode"], e, "EXHAUSTED_FINGERPRINT_SKIPPED", fp[:12]); continue
        out.append({"family": FAMILY, "task": TASK, "episode": parent["episode"],
                    "parent_source_id": parent["parent_source_id"], "event": e,
                    "plan": plan(FAMILY, stages, names, subtasks, e),
                    "proposal_fingerprint": fp,
                    "candidate_intervention": intervention,
                    "geometry_evidence": {"sweep_samples": SWEEP_SAMPLES,
                                          "conservative_clearance_m": clearance,
                                          "new_sampled_penetrations": []},
                    "validation_status": "NEEDS_STATIC_MESH_VALIDATION"})
        if max_per_parent and len(out) >= max_per_parent:
            break
    return out, rej
