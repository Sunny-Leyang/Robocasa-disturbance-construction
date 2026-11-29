"""D3 AlcoholServingPrep: deterministic exhaustive proposal generation.

Approved semantics (admission_discovery_d3_v2.patch_d3, unchanged):
  task D3 TRAIN, stage place, subtask PickPlaceCabinetToDining, language
  contains 'dining counter' and put/place; obstacle distr_counter,
  anchor decoration; near = eef within 0.30 m of anchor reg_bbox.
Improvement over the resident scanner: it sampled at most 12 near events
(sample_events(near, 12)) and one 9x9 grid; parents whose only feasible
event ranked beyond the sample were reported NO_CANDIDATE. Here every
legal near event and every grid offset is enumerated and totally ordered.
Exhausted fingerprints (e.g. episodes 52/53/93/98) are skipped, not retried.
Status stays NEEDS_STATIC_MESH_VALIDATION; mesh/visibility is Static's job.
"""
from __future__ import annotations
import numpy as np
from .core import legal_events, plan, fingerprint, Reject
from .geometry import point_aabb_distance, aabb_gap, support_margin, MIN_GAP_M, SUPPORT_MARGIN_M

TASK, FAMILY = "AlcoholServingPrep", "D3"
OBSTACLE, ANCHOR = "distr_counter", "decoration"
NEAR_M = 0.30
GRID = tuple(round(-0.3 + 0.075 * i, 10) for i in range(9))  # frozen 9x9, [-.3,.3]


def _lang_ok(text):
    t = " ".join(str(text).lower().split())
    return "dining counter" in t and ("place" in t or "put" in t)


def generate(parent, exhausted_fingerprints=frozenset(), max_per_parent=None):
    """parent: verified native-state/role inputs (see HANDOFF schema)."""
    rej = Reject()
    stages, names, subtasks = parent["stages"], parent["names"], parent["subtasks"]
    langs = parent["languages"]
    eef = np.asarray(parent["eef"], float)
    a_min, a_max = parent["anchor_bbox"]  # decoration reg_bbox, per frame or static
    events, _ = legal_events(stages, names, subtasks, FAMILY)
    near = []
    for e in events:
        if names[e] != "PickPlaceCabinetToDining" or not _lang_ok(langs[e]):
            rej.add(parent["episode"], e, "NO_OFFICIAL_COUNTER_WORKSPACE_ROLE"); continue
        d = point_aabb_distance(eef[e], np.asarray(a_min)[e] if np.asarray(a_min).ndim == 3 else a_min,
                                np.asarray(a_max)[e] if np.asarray(a_max).ndim == 3 else a_max)
        if d > NEAR_M:
            rej.add(parent["episode"], e, "EEF_NOT_NEAR_ANCHOR", round(d, 6)); continue
        near.append((d, e))
    near.sort()  # deterministic: (distance, event)
    o_min0 = np.asarray(parent["obstacle_bbox"][0], float)
    o_max0 = np.asarray(parent["obstacle_bbox"][1], float)
    s_min, s_max = (np.asarray(x, float) for x in parent["support_bbox_xy"])
    others = [(np.asarray(lo, float), np.asarray(hi, float)) for lo, hi in parent["other_bboxes"]]
    out = []
    for d_eef, e in near:
        poses = []
        for dx in GRID:
            for dy in GRID:
                if dx == 0.0 and dy == 0.0:
                    continue  # zero displacement is not a D3 intervention
                lo = o_min0 + [dx, dy, 0.0]; hi = o_max0 + [dx, dy, 0.0]
                margin = support_margin(lo[:2], hi[:2], s_min, s_max)
                if margin < SUPPORT_MARGIN_M:
                    rej.add(parent["episode"], e, "SUPPORT_MARGIN_LT_25MM", [dx, dy]); continue
                gap = min([aabb_gap(lo, hi, a, b) for a, b in others] + [1e9])
                egap = point_aabb_distance(eef[e], lo, hi)
                if gap < MIN_GAP_M or egap < MIN_GAP_M:
                    rej.add(parent["episode"], e, "AABB_GAP_LT_25MM", [dx, dy]); continue
                poses.append((-margin, -gap, abs(dx) + abs(dy), dx, dy, lo, hi, gap, egap))
        poses.sort(key=lambda r: r[:5])  # total order, no sampling
        for rank, (_, _, _, dx, dy, lo, hi, gap, egap) in enumerate(poses):
            intervention = {"object_name": OBSTACLE,
                            "target_xyz": ((lo + hi) / 2).tolist(),
                            "delta_xyz": [dx, dy, 0.0],
                            "support": {"projection_covers_with_25mm_margin": True,
                                        "outer_bbox_xy_margin_m": support_margin(lo[:2], hi[:2], s_min, s_max)},
                            "other_object_outer_aabb_gap_m": gap, "eef_proxy_gap_m": egap,
                            "eef_to_target_center_m": float(np.linalg.norm(eef[e] - (lo + hi) / 2))}
            fp = fingerprint(FAMILY, TASK, parent["parent_source_id"], e,
                             parent["obstacle_body"], intervention, parent["source_files"])
            if fp in exhausted_fingerprints:
                rej.add(parent["episode"], e, "EXHAUSTED_FINGERPRINT_SKIPPED", fp[:12]); continue
            out.append({"family": FAMILY, "task": TASK, "episode": parent["episode"],
                        "parent_source_id": parent["parent_source_id"], "event": e,
                        "plan": plan(FAMILY, stages, names, subtasks, e),
                        "proposal_fingerprint": fp, "pose_rank_in_event": rank,
                        "eef_anchor_distance_m": d_eef,
                        "candidate_intervention": intervention,
                        "validation_status": "NEEDS_STATIC_MESH_VALIDATION",
                        "geometry_evidence": {"type": "OUTER_BBOX_COUNTER_ISLAND_GRID_NOT_MESH",
                                              "actual_support_and_all_scene_mesh_clearance": "UNKNOWN"}})
            if max_per_parent and len(out) >= max_per_parent:
                return out, rej
    out.sort(key=lambda c: (c["eef_anchor_distance_m"], c["event"], c["pose_rank_in_event"]))
    return out, rej
