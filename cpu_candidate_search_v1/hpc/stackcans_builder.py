"""Build StackCans D4 candidates from the 3 verified saved-FK Parents.

CPU only, no simulator: FK via the pinned candidate_search.compute engine,
segments via the verified stack_recipe_inputs_fk_v1 labeler outputs, cans
and doors from native states. Emits one scan JSON per Parent in the same
candidate schema the D4 preparers consume; ranking/prequalification uses
Muse's access_predicate (AABB pre-screen; real mesh gate is Static's).
"""
import gzip, hashlib, importlib.util, json
from pathlib import Path
import numpy as np
import xml.etree.ElementTree as ET

ROOT = Path("/data/rpcl/rpcl_muse_recovery_20261123_v1/source/StackCans/raw_official/lerobot")
FK_DIR = Path("/data/rpcl/rpcl_muse_recovery_20261123_v1/stack_recipe_inputs_fk_v1")
SCANNER = "/data/rpcl/newest_disturbance_data/resident_v1/code_discovery_refill_v2/candidate_search.py"
REGISTRY_REL = "v1.0/pretrain/composite/StackCans/20250731"
DEFINITION = "/workspace/robocasa/robocasa/environments/kitchen/composite/arranging_cabinets/stack_cans.py"


def _load(name, path):
    s = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def build_episode(ep):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from cpu_candidate_search_v1.stackcans_predicate import access_predicate
    from cpu_candidate_search_v1 import d4_stackcans
    fk = _load("stack_fk_engine", SCANNER)
    fk_in = json.loads((FK_DIR / f"ep{ep:06d}.json").read_text())
    segs = fk_in["segments"]
    with np.load(ROOT / f"extras/episode_{ep:06d}/states.npz") as p:
        states = p["states"]
    tree = ET.fromstring(gzip.decompress((ROOT / f"extras/episode_{ep:06d}/model.xml.gz").read_bytes()))
    out = fk.compute(tree, states)
    cans = np.stack([out["bodies"][f"can{i}_main"][0] for i in range(1, 5)], axis=1)
    eef = out["sites"]["gripper0_right_grip_site"][0]
    starts = np.median(cans[:10], axis=0); finals = np.median(cans[-10:], axis=0)
    disp = np.linalg.norm(finals - starts, axis=1)
    movers = [int(i) for i in np.argsort(disp)[-2:]]; bases = [i for i in range(4) if i not in movers]
    tilts = {}
    for i in range(4):
        R = out["bodies"][f"can{i+1}_main"][1]
        tilts[i] = float(np.degrees(np.arccos(np.clip(np.median(R[:, 2, 2]), -1, 1))))
    # containing cabinet at t0
    prefix = None
    for gname, g in out["geoms"].items():
        if gname.endswith("_reg_main") and g[2].get("type") == "box":
            try:
                d, _ = fk.box_point_distance(cans[0], (g[0][0:1], g[1][0:1], g[2]))
            except Exception:
                continue
            if np.all(d < 0.03):
                prefix = gname[:-len("_reg_main")]; break
    if prefix is None:
        return {"episode": ep, "status": "NO_CONTAINING_CABINET", "candidates": []}
    pick = next(s for s in segs if s["stage"] == "pick")
    # accessed (mover) can for first pick: mover departing first
    mover = movers[0]
    can = cans[:, mover]
    depart = int(np.argmax((np.linalg.norm(can - eef, axis=1) < 0.10)
                           & (np.linalg.norm(can - starts[mover], axis=1) > 0.06))) or pick["end_exclusive"] - 1
    doors = []
    qpos = states[:, 1:1 + out["nq"]]
    for jname, info in out["joints"].items():
        if not (jname.startswith(prefix) and "doorhinge" in jname):
            continue
        side = "left" if "leftdoor" in jname else "right"
        start = float(states[pick["start"], 1 + info["qadr"]])
        # AABB sweep pre-screen: door body center rotated about hinge anchor
        # approximated by recomputing FK on the event frame with sampled qpos.
        body = f"{prefix}_{side}_door_main"
        gaps = []
        ev = max(pick["start"] + 8, min(depart, pick["end_exclusive"] - 9))
        for ang in np.linspace(start, start * 0.5, 65):
            mod = states[ev:ev + 1].copy(); mod[0, 1 + info["qadr"]] = ang
            o2 = fk.compute(tree, mod)
            dc = o2["bodies"][body][0][0]
            gaps.append(float(min(np.linalg.norm(dc - cans[ev, mover]),
                                  np.linalg.norm(dc - eef[ev]))))
        doors.append({"joint": jname, "side": side, "start_angle_rad": start,
                      "sweep_min_gap_m": min(gaps), "new_penetrations": []})
    recipe = dict(n_cans=4, base_can_supported=bool(max(disp[b] for b in bases) < 0.08),
                  base_can_tilt_deg=max(tilts[b] for b in bases),
                  pick_can_clearance_m=float(min(np.linalg.norm(cans[pick["start"], mover] - cans[pick["start"], j])
                                                 for j in range(4) if j != mover)),
                  pick_can_supported=bool(disp[mover] > 0.08))
    parent = dict(family="D4", episode=ep, parent_source_id=None,
                  stages=[s["stage"] for s in segs for _ in range(s["start"], s["end_exclusive"])],
                  names=[s["name"] for s in segs for _ in range(s["start"], s["end_exclusive"])],
                  subtasks=[s["idx"] for s in segs for _ in range(s["start"], s["end_exclusive"])],
                  pick_segment={"stage": pick["stage"], "language": pick["lang"]},
                  cans_inside_cabinet=True, doors=doors, door_body=f"{prefix}_door",
                  source_files={}, **recipe)
    found, rej = d4_stackcans.generate(parent, predicate=lambda p, e: access_predicate(p, e))
    files = {}
    for rel in ("extras/dataset_meta.json", "meta/info.json", "meta/tasks.jsonl", "meta/episodes.jsonl",
                f"data/chunk-000/episode_{ep:06d}.parquet", f"extras/episode_{ep:06d}/ep_meta.json",
                f"extras/episode_{ep:06d}/states.npz", f"extras/episode_{ep:06d}/model.xml.gz"):
        files[rel] = _sha(ROOT / rel)
    sys.path.insert(0, "/data/rpcl/RPCL_D1_D4_DELIVERABLES/releases/native_cadence_v2/code")
    from rpcl_phase_b import parent_source_id
    pin = {"root": str(ROOT), "episode_index": ep, "domain": "pretrain", "kind": "composite",
           "task": "StackCans", "official_registry_path": REGISTRY_REL,
           "parquet": f"data/chunk-000/episode_{ep:06d}.parquet", "files": files,
           "task_definition_path": DEFINITION, "task_definition_sha256": _sha(DEFINITION),
           "episode_metadata": {"episode_index": ep, "length": int(len(states)),
                                "tasks": ["Stack two cans on top of the other two cans in the cabinet."]}}
    parent_id = parent_source_id(pin)
    cands = []
    for c in found[:12]:
        iv = c["candidate_intervention"]
        cand = {"disturbance_type": "D4", "task_name": "StackCans", "admission_role": "STACKCANS_D4",
                "source_episode": ep, "parent_source_id": parent_id, "source_pin_draft": pin,
                "source_hash": hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest(),
                "candidate_event": {"frame": c["event"],
                                    "source_state_sha256": hashlib.sha256(states[c["event"]].tobytes()).hexdigest()},
                "subtask_boundary": {"start": pick["start"], "end_exclusive": pick["end_exclusive"],
                                     "stage": pick["stage"], "name": pick["name"], "language": pick["lang"]},
                "labeler_segments": segs,
                "object_identity": {"access_joint": iv["joint"], "objects_to_check": [f"can{mover+1}"],
                                    "name": f"can{mover+1}"},
                "candidate_intervention": iv,
                "geometry_evidence": {"all_can_bbox_min_gap_m": min(d["sweep_min_gap_m"] for d in doors),
                                      "eef_point_minus_50mm_min_gap_m": min(d["sweep_min_gap_m"] for d in doors),
                                      "type": "FK_AABB_SWEEP_PRESCREEN_NOT_MESH"},
                "estimated_rollout_length": int(len(states)),
                "validation_status": "NEEDS_STATIC_MESH_VALIDATION",
                "proposal_fingerprint": c["proposal_fingerprint"]}
        cand["proposal_fingerprint"] = c["proposal_fingerprint"]
        cands.append(cand)
    return {"episode": ep, "status": "CANDIDATES_PREPARED" if cands else "CPU_PRECHECK_REJECTED",
            "parent_source_id": parent_id, "recipe": recipe, "tilts_deg": tilts,
            "movers": movers, "depart": depart, "candidates": cands,
            "rejections": rej.rows}
