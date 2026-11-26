"""CPU supplier v2: v4 tick + validated v2 quality gates + Task-first adapters.

Preserves the v4 contract exactly (ResidentPort source-only, cpu overlay,
single legacy cpu_step, CPU_SUPPLY_STATUS.json, no GPU). Adds, per tick:
  1. Q9 registry preflight via pinned rpcl_gates (fail closed).
  2. Adapter discovery for uncovered (family, task) pairs: official
     Pretrain24 parent listing recorded into `scanned` as
     ADAPTER_PARENT_INVENTORIED. No candidate is fabricated; Static
     preparation still requires a per-task recipe downstream.
Tasks whose source tree is absent fail closed and stay explicit gaps.
"""
import argparse, json, os, re, sys, time, traceback
from pathlib import Path

HERE = Path('/data/rpcl/rpcl_integrated_repair_20261124_v1/static_source_v5/runtime')
sys.path.insert(0, str(HERE))
sys.path.insert(0, "/data/rpcl/rpcl_stageb_recovery_20261123_v1/workflow_speed_v4")
CANDIDATE = Path("/data/rpcl/rpcl_stageb_candidate_v2_20261124")
sys.path.insert(0, str(CANDIDATE))
sys.path.insert(0, str(CANDIDATE / "runtime_candidate_v2"))

from orchestrator import atomic, pinned, read, load  # noqa: E402
from resident_port import ResidentPort  # noqa: E402
from rpcl_gates.q9_registry import discovery_pairs, validate_registry  # noqa: E402
sys.path.insert(0,str(Path(__file__).resolve().parent))
from muse_source_inventory_v1 import AdapterError, inventory  # noqa: E402

ADAPTER_VERSION_TAG = "rpcl_gates/1.1+official_raw_source_routes/v1"
EP_RE = re.compile(r"episode_(\d+)\.hdf5$")


def q9_rows(resident):
    owners = resident.q9_guard.owners()
    rows = []
    for task, owner in owners.items():
        family, split = (owner["family"], owner["split"]) if isinstance(owner, dict) else owner
        rows.append({"family": family, "task": task, "split": str(split).upper()})
    validate_registry(rows)
    return rows


def adapter_pass(port, rows):
    """Inventory uncovered tasks; insert unscanned parents. Returns report."""
    resident = port.r
    ctx = resident.controlled_context.build_context(
        resident.read(resident.SERVICE / "production_index.json"),
        resident.q9_guard.owners())
    covered = {task for (fam, task), count in ctx["formal_counts"].items() if count}
    order = discovery_pairs(rows, covered)
    base_adapter_sha = resident.sha(CANDIDATE / "runtime_candidate_v2" / "source_adapters.py")
    report = {"task_order_v2": [list(pair) for pair in order], "tasks": {}, "gaps": []}
    for family, task in order:
        adapter_sha = resident.sha(HERE / "muse_source_inventory_v1.py") if task in ("StackCans","RestockPantry") else base_adapter_sha
        try:
            inv = inventory(family, task, limit=200)
        except AdapterError as error:
            report["gaps"].append({"task": task, "family": family,
                                   "reason": "SOURCE_ADAPTER_FAIL_CLOSED:" + str(error)})
            continue
        seen = {row[0] for row in port.db.execute(
            "SELECT parent FROM scanned WHERE family=? AND task=? AND version=?",
            (family, task, adapter_sha))}
        evidence = Path(port.root) / "ADAPTER_DISCOVERY_V2" / ("%s_%s.json" % (family, task))
        new = 0
        for parent in inv["parents"]:
            pid = parent["parent_source_id"]
            if pid in seen:
                continue
            ep = parent.get("episode_index")
            if ep is None:
                match = EP_RE.search(parent["episode"])
                if not match:
                    continue
                ep = int(match.group(1))
            if type(ep) is not int or ep < 0:
                raise AdapterError("INVALID_SOURCE_EPISODE_INDEX")
            port.db.execute(
                "INSERT OR IGNORE INTO scanned VALUES (?,?,?,?,?,?,?)",
                (family, task, pid, adapter_sha, ep,
                 "ADAPTER_PARENT_INVENTORIED", str(evidence)))
            new += 1
        port.db.commit()
        atomic(evidence, {"family": family, "task": task, "source": inv["source"],
                          "provenance_required": inv["provenance_required"],
                          "parents_inventoried_total": len(inv["parents"]),
                          "new_this_tick": new, "adapter_sha256": adapter_sha,
                          "version": ADAPTER_VERSION_TAG})
        report["tasks"]["%s/%s" % (family, task)] = {
            "parents_total": len(inv["parents"]), "new_this_tick": new}
    report["new_parents_total"] = sum(t["new_this_tick"] for t in report["tasks"].values())
    return report


ALCOHOL_CODE = Path("/data/rpcl/rpcl_task_admission_20261117_v1/code")
ALCOHOL_HOME = Path("/data/rpcl/rpcl_task_admission_resident_20261117_v1")


def recipe_pass(port):
    """AlcoholServingPrep recipe: fresh d3_v2 scan -> v2 preparer -> READY_STATIC.

    Bounded: at most 2 new episode scans per tick, stops at MAX_READY buffer.
    Every failure is recorded; no candidate is fabricated or gate weakened.
    """
    import importlib.util, sqlite3, subprocess
    resident = port.r
    ready = port.db.execute(
        "SELECT count(*) FROM candidate WHERE family='D3' AND task='AlcoholServingPrep' "
        "AND status IN ('READY_STATIC','LEASE_IN_FLIGHT')").fetchone()[0]
    if ready >= resident.MAX_READY:
        return {"status": "QUALITY_BUFFER_FULL", "ready_static": ready}
    sys.path[:0] = [str(ALCOHOL_HOME), str(ALCOHOL_CODE)]
    import admission_discovery_d3_v2 as approved
    ctx = approved.source_context("D3", "AlcoholServingPrep")
    tried = {row[0] for row in port.db.execute(
        "SELECT episode FROM candidate WHERE task='AlcoholServingPrep'")}
    attempted = set(resident.kv(port.db, "alcohol_v2scan_attempted", []))
    loader = importlib.util.spec_from_file_location(
        "alcohol_preparer_v2", ALCOHOL_CODE / "prepare_alcohol_static_taskfirst_v2.py")
    preparer = importlib.util.module_from_spec(loader); loader.loader.exec_module(preparer)
    import lease_ticket_task_first_v1_10_load53 as lease
    import task_first_policy as policy
    report = {"status": "NO_NEW_CANDIDATE", "scanned": [], "ready_static_before": ready}
    scans = 0
    for entry in sorted(ctx["inventory"], key=lambda r: (r["length"], r["episode_index"])):
        if scans >= 2 or ready >= resident.MAX_READY:
            break
        episode = entry["episode_index"]
        if episode in tried or episode in attempted:
            continue
        scans += 1
        attempted.add(episode)
        proc = subprocess.run(
            [sys.executable, "-B", str(ALCOHOL_CODE / "admission_discovery_d3_v2.py"),
             "scan", "D3", "AlcoholServingPrep", "--episode", str(episode)],
            env=dict(os.environ, CUDA_VISIBLE_DEVICES="", MUJOCO_GL="disable"),
            text=True, capture_output=True, timeout=180)
        try:
            scan = json.loads(proc.stdout)
        except ValueError:
            report["scanned"].append({"episode": episode, "status": "SCAN_UNPARSEABLE"})
            continue
        report["scanned"].append({"episode": episode, "status": scan.get("status")})
        if scan.get("status") != "CANDIDATES_PREPARED":
            continue
        scan_dst = ALCOHOL_HOME / "scan" / ("D3_AlcoholServingPrep_%04d_8628c1df.json" % episode)
        if not scan_dst.exists():
            scan_dst.write_text(json.dumps(scan))
        for candidate in sorted(scan["candidates"], key=lambda c: c["candidate_event"]["frame"]):
            case = ALCOHOL_CODE.parent / "cases" / (
                "firsttask_alcohol_ep%d_e%d_v2scan" % (episode, candidate["candidate_event"]["frame"]))
            if case.exists():
                continue
            try:
                packet = preparer.prepare(scan_dst, candidate["proposal_fingerprint"], case)
            except (ValueError, KeyError, OSError) as error:
                report.setdefault("prepare_rejected", []).append(
                    {"episode": episode, "reason": str(error)[:200]})
                continue
            spec = json.loads(Path(packet["path"]).read_bytes())
            lease.verify(Path(packet["path"]), packet["sha256"])
            if not policy.task_allowed(spec):
                report.setdefault("prepare_rejected", []).append(
                    {"episode": episode, "reason": "TASK_NOT_ALLOWED"})
                continue
            with sqlite3.connect(ALCOHOL_HOME / "admission.sqlite3", timeout=5) as db:
                db.execute("BEGIN IMMEDIATE")
                cur = db.execute(
                    "INSERT OR IGNORE INTO candidate (id,family,task,parent,episode,event,status,spec,spec_sha,updated) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (spec["resident_proposal_fingerprint"], "D3", "AlcoholServingPrep",
                     packet["parent"], episode, spec["event"], "READY_STATIC",
                     packet["path"], packet["sha256"], time.time()))
                inserted = cur.rowcount
            report.update(status="NEW_READY_STATIC_FROZEN", episode=episode,
                          event=spec["event"], inserted=inserted, spec=packet["path"])
            ready += inserted
            break
    resident.put(port.db, "alcohol_v2scan_attempted", sorted(attempted))
    report["ready_static_after"] = ready
    return report


def recipe_restock(port):
    """RestockBowls recipe: bounded freeze via the v5 freeze driver.

    One new episode scan per tick, stops at the MAX_READY buffer; the
    driver enqueues only through the resident q9-guarded enqueue.
    """
    import subprocess
    resident = port.r
    ready = port.db.execute(
        "SELECT count(*) FROM candidate WHERE family='D1' AND task='RestockBowls' "
        "AND status IN ('READY_STATIC','LEASE_IN_FLIGHT')").fetchone()[0]
    if ready >= resident.MAX_READY:
        return {"status": "QUALITY_BUFFER_FULL", "ready_static": ready}
    sys.path[:0] = [str(ALCOHOL_HOME), str(ALCOHOL_CODE)]
    import admission_discovery_restock_v1 as restock
    ctx = restock.source_context("D1", "RestockBowls")
    tried = {row[0] for row in port.db.execute(
        "SELECT episode FROM candidate WHERE task='RestockBowls'")}
    attempted = set(resident.kv(port.db, "restock_v1scan_attempted", []))
    report = {"status": "NO_NEW_CANDIDATE", "ready_static_before": ready}
    for entry in sorted(ctx["inventory"], key=lambda r: (r["length"], r["episode_index"])):
        episode = entry["episode_index"]
        if episode in tried or episode in attempted:
            continue
        attempted.add(episode)
        proc = subprocess.run(
            [sys.executable, "-B",
             str(HERE / "restock_freeze_driver_source_v2.py"),
             str(episode)],
            env=dict(os.environ, CUDA_VISIBLE_DEVICES="", MUJOCO_GL="disable"),
            text=True, capture_output=True, timeout=600)
        report.update(scanned_episode=episode, driver_tail=proc.stdout.strip().splitlines()[-1][:300]
                      if proc.stdout.strip() else proc.stderr.strip()[-300:])
        if '"ENQUEUED"' in proc.stdout:
            report["status"] = "NEW_READY_STATIC_FROZEN"
            ready += 1
        break
    resident.put(port.db, "restock_v1scan_attempted", sorted(attempted))
    report["ready_static_after"] = ready
    return report


def recipe_washing(port):
    """ReturnWashingSupplies recipe: bounded freeze via the v5 driver."""
    import subprocess
    resident = port.r
    ready = port.db.execute(
        "SELECT count(*) FROM candidate WHERE family='D4' AND task='ReturnWashingSupplies' "
        "AND status IN ('READY_STATIC','LEASE_IN_FLIGHT')").fetchone()[0]
    if ready >= resident.MAX_READY:
        return {"status": "QUALITY_BUFFER_FULL", "ready_static": ready}
    sys.path[:0] = [str(ALCOHOL_HOME), str(ALCOHOL_CODE)]
    import admission_discovery_washing_v1 as washing
    ctx = washing.source_context("D4", "ReturnWashingSupplies")
    tried = {row[0] for row in port.db.execute(
        "SELECT episode FROM candidate WHERE task='ReturnWashingSupplies'")}
    attempted = set(resident.kv(port.db, "washing_v1scan_attempted", []))
    report = {"status": "NO_NEW_CANDIDATE", "ready_static_before": ready}
    for entry in sorted(ctx["inventory"], key=lambda r: (r["length"], r["episode_index"])):
        episode = entry["episode_index"]
        if episode in tried or episode in attempted:
            continue
        attempted.add(episode)
        proc = subprocess.run(
            [sys.executable, "-B",
             str(HERE / "washing_freeze_driver_source_v2.py"),
             str(episode)],
            env=dict(os.environ, CUDA_VISIBLE_DEVICES="", MUJOCO_GL="disable"),
            text=True, capture_output=True, timeout=600)
        report.update(scanned_episode=episode, driver_tail=proc.stdout.strip().splitlines()[-1][:300]
                      if proc.stdout.strip() else proc.stderr.strip()[-300:])
        if '"ENQUEUED"' in proc.stdout:
            report["status"] = "NEW_READY_STATIC_FROZEN"
            ready += 1
        break
    resident.put(port.db, "washing_v1scan_attempted", sorted(attempted))
    report["ready_static_after"] = ready
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    config = read(args.config)
    start = time.time()
    port = ResidentPort(config, source_only=True)
    resident = port.r
    rows = q9_rows(resident)  # fail closed before any discovery write
    if args.inspect:
        ctx = resident.controlled_context.build_context(
            resident.read(resident.SERVICE / "production_index.json"),
            resident.q9_guard.owners())
        covered = sorted(t for (f, t), c in ctx["formal_counts"].items() if c)
        print(json.dumps({
            "status": "SOURCE_ONLY_CPU_INSPECTION_V2", "init_wall_s": time.time() - start,
            "full_factory_initialized": False, "gpu_used": False,
            "task_order_legacy": [list(p) for p in resident.TASK_ORDER],
            "task_order_v2": [list(p) for p in discovery_pairs(rows, set(covered))],
            "covered_tasks": covered, "gates": "rpcl_gates/1.1 PREFLIGHT_PASS",
            "reduced_health": resident.reduced_health(),
            "load": list(os.getloadavg())}))
        port.db.close()
        return
    overlay = load(pinned(config["cpu_overlay"]), "taskfirst_cpu_refill_single_control_delta")
    overlay.attach(resident, successor_binding=config.get("source_supply_successor"))
    counts = lambda: dict(  # noqa: E731
        parents=port.db.execute("SELECT count(DISTINCT parent) FROM scanned").fetchone()[0],
        task_family_pairs=port.db.execute(
            "SELECT count(*) FROM (SELECT DISTINCT family, task FROM scanned)").fetchone()[0],
        candidates=port.db.execute("SELECT count(*) FROM candidate").fetchone()[0])
    before = counts()
    init_wall_s = time.time() - start
    try:
        phase = resident.cpu_step(port.db, resident.sha(resident.DISCOVERY), source_only=True)
        adapter = adapter_pass(port, rows)
        try:
            recipe = recipe_pass(port)
        except Exception as error:
            recipe = {"status": "RECIPE_BLOCKED", "error": str(error)[:300], "task": "AlcoholServingPrep"}
        try:
            recipe_r = recipe_restock(port)
        except Exception as error:  # recipe failure must not kill the supplier tick
            recipe_r = {"status": "RECIPE_BLOCKED", "error": str(error)[:300]}
        try:
            recipe_w = recipe_washing(port)
        except Exception as error:  # recipe failure must not kill the supplier tick
            recipe_w = {"status": "RECIPE_BLOCKED", "error": str(error)[:300]}
        after = counts()
        result = dict(
            status="V2_ADAPTER_DISCOVERY_ADVANCED" if adapter["new_parents_total"] else phase,
            at_unix=time.time(), wall_s=time.time() - start, init_wall_s=init_wall_s,
            full_factory_initialized=False, before=before, after=after,
            delta={key: after[key] - before[key] for key in before},
            source_only=True, gpu_used=False,
            original_cursor_and_reject_cache_preserved=True,
            runtime_candidate="v2", gates_version="rpcl_gates/1.1",
            task_order_v2=adapter["task_order_v2"], adapter_discovery=adapter["tasks"],
            recipe_alcohol=recipe, recipe_restock=recipe_r, recipe_washing=recipe_w,
            unsupported_adapter_gaps=adapter["gaps"],
            independent_discovery_services_preserved=True)
    except Exception as error:
        result = dict(status="BLOCKED_CPU_SUPPLY_CODE", at_unix=time.time(),
                      error=str(error), traceback=traceback.format_exc(),
                      gpu_used=False, source_only=True, runtime_candidate="v2")
    atomic(Path(config["root"]) / "CPU_SUPPLY_STATUS.json", result)
    print(json.dumps(result))
    if result["status"] == "BLOCKED_CPU_SUPPLY_CODE":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
