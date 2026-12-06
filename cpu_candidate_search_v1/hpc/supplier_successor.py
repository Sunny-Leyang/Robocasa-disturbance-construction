"""Muse candidate-search successor for the existing CPU Supplier delegate.

Runs AFTER the original delegate tick (unchanged). Per tick, bounded:
  Alcohol/Washing: rank every pooled official scan candidate with Muse's
  deterministic total order, skip attempted/exhausted fingerprints, freeze
  at most 1 new proposal per Task through the ORIGINAL preparer (which
  re-runs every original gate) into READY_STATIC. Multiple proposals for
  one Parent/Event get fingerprint-suffixed case dirs (no collision).
  StackCans: build Parents from the 3 verified saved-FK inputs and run
  Muse's recipe; without an approved access predicate it fails closed
  and the rejection is persisted (never invented).
State (cursors/attempted/rejections) lives in muse_candidate_search_v1/
beside CPU_SUPPLY_STATUS.json -- the canonical Ledger is never written.
CPU only: CUDA_VISIBLE_DEVICES='' enforced, no simulator import here.
"""
import argparse, json, os, sqlite3, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # deployed: package beside this file
sys.path.insert(0, str(HERE.parent))  # local layout: hpc/ inside package parent
ORIGINAL_DELEGATE = Path("/data/rpcl/rpcl_branch_production_20261124_v1/continuous_v1/autonomous_service_v4/cpu_supply_static_source_p0.py")
HOME = Path("/data/rpcl/rpcl_task_admission_resident_20261117_v1")
CODE = Path("/data/rpcl/rpcl_task_admission_20261117_v1/code")
ROOT = Path("/data/rpcl/rpcl_autonomous_taskfirst_20261122_v1")
STATE = ROOT / "muse_candidate_search_v1" / "STATE.v1.json"
MAX_READY = 4  # mirror existing buffer ceiling; never flood Static


def load_state():
    try:
        return json.loads(STATE.read_text())
    except (FileNotFoundError, ValueError):
        return {"attempted_fingerprints": [], "cursors": {}, "rejections": []}


def save_state(s):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=2))
    tmp.replace(STATE)


def rank_alcohol(c):
    iv = c["candidate_intervention"]
    return (-iv["support"]["outer_bbox_xy_margin_m"], -iv["other_object_outer_aabb_gap_m"],
            iv["eef_to_target_center_m"], c["candidate_event"]["frame"], c["proposal_fingerprint"])


def rank_washing(c):
    g = c["geometry_evidence"]
    return (-min(g["all_bowl_bbox_min_gap_m"], g["eef_point_minus_50mm_min_gap_m"]),
            c["candidate_event"]["frame"], c["proposal_fingerprint"])


TASKS = {
    "AlcoholServingPrep": ("D3", "D3_AlcoholServingPrep_*_8628c1df.json", rank_alcohol,
                           "prepare_alcohol_static_taskfirst_v2.py", "firsttask_alcohol"),
    "ReturnWashingSupplies": ("D4", "D4_ReturnWashingSupplies_*_washingv1.json", rank_washing,
                              "prepare_washing_static_v1.py", "firsttask_washing"),
}


def muse_tick(state):
    import importlib.util
    out = {}
    with sqlite3.connect(HOME / "admission.sqlite3", timeout=5) as db:
        tried_eps = {t: {r[0] for r in db.execute("SELECT episode FROM candidate WHERE task=?", (t,))}
                     for t in TASKS}
        ready = {t: db.execute("SELECT count(*) FROM candidate WHERE task=? AND status='READY_STATIC'",
                               (t,)).fetchone()[0] for t in TASKS}
    attempted = set(state["attempted_fingerprints"])
    for task, (family, pattern, rank, preparer_name, prefix) in TASKS.items():
        if ready[task] >= MAX_READY:
            out[task] = {"status": "QUALITY_BUFFER_FULL", "ready_static": ready[task]}
            continue
        pooled = []
        for scan_path in sorted((HOME / "scan").glob(pattern)):
            scan = json.loads(scan_path.read_bytes())
            if scan.get("status") != "CANDIDATES_PREPARED":
                continue
            for c in scan["candidates"]:
                if c["proposal_fingerprint"] in attempted:
                    continue
                pooled.append((rank(c), scan_path, c))
        pooled.sort(key=lambda x: x[0])
        out[task] = {"status": "NO_NEW_CANDIDATE", "pooled_untried": len(pooled)}
        for _, scan_path, c in pooled[:8]:  # bounded attempts per tick
            ep, ev = c["source_episode"], c["candidate_event"]["frame"]
            case = CODE.parent / "cases" / f"{prefix}_ep{ep}_e{ev}_muse_{c['proposal_fingerprint'][:8]}"
            attempted.add(c["proposal_fingerprint"])
            if case.exists():
                continue
            spec = importlib.util.spec_from_file_location(f"muse_prep_{task}", CODE / preparer_name)
            mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
            try:
                packet = mod.prepare(scan_path, c["proposal_fingerprint"], case)
            except (ValueError, KeyError, OSError) as e:
                state["rejections"].append({"task": task, "episode": ep, "event": ev,
                                            "reason": str(e)[:200], "at": time.time()})
                continue
            sys.path[:0] = [str(HOME), str(CODE)]
            import task_first_policy as policy
            spec_doc = json.loads(Path(packet["path"]).read_bytes())
            if task == "AlcoholServingPrep":  # washing's original path has no lease gate
                import lease_ticket_task_first_v1_10_load53 as lease
                try:
                    lease.verify(Path(packet["path"]), packet["sha256"])
                except ValueError as e:
                    state["rejections"].append({"task": task, "episode": ep, "event": ev,
                                                "reason": "LEASE_" + str(e)[:160], "at": time.time()})
                    continue
            if not policy.task_allowed(spec_doc):
                state["rejections"].append({"task": task, "episode": ep, "event": ev,
                                            "reason": "TASK_NOT_ALLOWED", "at": time.time()})
                continue
            with sqlite3.connect(HOME / "admission.sqlite3", timeout=5) as db:
                db.execute("BEGIN IMMEDIATE")
                cur = db.execute(
                    "INSERT OR IGNORE INTO candidate (id,family,task,parent,episode,event,status,spec,spec_sha,updated)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (spec_doc["resident_proposal_fingerprint"], family, task, packet["parent"], ep,
                     spec_doc["event"], "READY_STATIC", packet["path"], packet["sha256"], time.time()))
            state["cursors"][task] = {"episode": ep, "event": ev, "at": time.time()}
            out[task] = {"status": "NEW_READY_STATIC_FROZEN", "episode": ep, "event": ev,
                         "inserted": cur.rowcount, "pooled_untried": len(pooled)}
            break
    # StackCans: verified FK parents, fail closed without approved predicate.
    from cpu_candidate_search_v1 import d4_stackcans
    fk_dir = Path("/data/rpcl/rpcl_muse_recovery_20261123_v1/stack_recipe_inputs_fk_v1")
    stack = {"parents": 0, "candidates": 0}
    for f in sorted(fk_dir.glob("ep*.json")):
        d = json.loads(f.read_bytes())
        segs = d["segments"]
        recipe = d.get("can_recipe_inputs")  # FK-geometry fields, if frozen
        if not recipe:
            state["rejections"].append({"task": "StackCans", "episode": d["episode"], "event": None,
                                        "reason": "REQUIRES_TASK_SPECIFIC_PREDICATE_AND_FK_CAN_GEOMETRY",
                                        "at": time.time()})
            stack["parents"] += 1
            continue
        parent = dict(family="D4", episode=d["episode"], parent_source_id=f"stackcans_ep{d['episode']}",
                      stages=[s["stage"] for s in segs for _ in range(s["start"], s["end_exclusive"])],
                      names=[s["name"] for s in segs for _ in range(s["start"], s["end_exclusive"])],
                      subtasks=[s["idx"] for s in segs for _ in range(s["start"], s["end_exclusive"])],
                      door_body="cabinet", source_files={}, **recipe)
        found, rej = d4_stackcans.generate(parent, predicate=None)
        stack["parents"] += 1; stack["candidates"] += len(found)
        for r in rej.rows:
            state["rejections"].append({"task": "StackCans", **r, "at": time.time()})
    out["StackCans"] = {"status": "PREDICATE_GATE_CLOSED", **stack}
    state["attempted_fingerprints"] = sorted(attempted)
    save_state(state)
    return out


def main():
    p = argparse.ArgumentParser(); p.add_argument("--config", type=Path, required=True)
    a = p.parse_args()
    if os.environ.get("CUDA_VISIBLE_DEVICES") != "":
        raise SystemExit("CPU_ONLY_EMPTY_CUDA_VISIBLE_DEVICES_REQUIRED")
    # 1) original delegate tick, unchanged
    r = subprocess.run([sys.executable, "-B", str(ORIGINAL_DELEGATE), "--config", str(a.config)],
                       env=dict(os.environ, CUDA_VISIBLE_DEVICES="", MUJOCO_GL="disable"))
    if r.returncode:
        raise SystemExit(r.returncode)
    # 2) Muse replenishment tick
    result = {"status": "MUSE_CANDIDATE_SEARCH_TICK", "at_unix": time.time(),
              "gpu_used": False, "tasks": muse_tick(load_state())}
    (ROOT / "muse_candidate_search_v1").mkdir(parents=True, exist_ok=True)
    (ROOT / "muse_candidate_search_v1" / "LAST_TICK.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
