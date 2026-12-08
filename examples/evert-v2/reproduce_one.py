"""Run one existing EVERT recipe in a fresh experiment directory."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

CODE = Path(__file__).resolve().parents[2] / "evert"
sys.path.insert(0, str(CODE))
from evert_disturbance_v2.common import SCHEMA, fingerprint

FOOD_CLEANUP = "a1bc3eb4585b0046e715cf160885d1a91cb17a810fab3813f47e9e53a54f6c92"


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stage(inputs, out, job_id):
    require(not out.is_relative_to(inputs), "Choose an output outside the input release.")
    require(re.fullmatch(r"[a-f0-9]{64}", job_id), "Expected a full recipe job ID.")
    config = (inputs / "CONFIG.json").read_bytes()
    owners = (inputs / "TASK_SPLIT.json").read_bytes()
    queue = (inputs / "QUEUE.json").read_bytes()
    require(json.loads(config)["schema"] == SCHEMA, "Incompatible config schema.")
    jobs = [j for j in json.loads(queue)["jobs"] if j["id"] == job_id]
    require(len(jobs) == 1, "Expected one exact job ID in the queue.")
    job = jobs[0]
    require(fingerprint({k: v for k, v in job.items() if k != "id"}) == job_id,
            "The stored recipe no longer matches its generation-time job ID.")
    require(job["family"] in {"D1", "D2", "D3", "D4"} and job["split"] in {"TRAIN", "VAL"},
            "Unrecognized family or split.")
    matches = [r for r in json.loads(owners)["owners"] if r["task"] == job["task"]]
    require(len(matches) == 1 and (matches[0]["family"], matches[0]["split"]) == (job["family"], job["split"]),
            "Recipe and task ownership disagree.")
    require(job["task"] == job["source_pin"]["task"] and job["episode"] == job["source_pin"]["episode_index"],
            "Recipe and official source identity disagree.")
    out.mkdir(exist_ok=False)
    (out / "CONFIG.json").write_bytes(config)
    (out / "TASK_SPLIT.json").write_bytes(owners)
    (out / "QUEUE.json").write_text(json.dumps({"schema": SCHEMA, "jobs": jobs}) + "\n")
    return job, json.loads(config), {name: hashlib.sha256(raw).hexdigest() for name, raw in
                                    [("CONFIG.json", config), ("TASK_SPLIT.json", owners), ("QUEUE.json", queue)]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inputs", required=True, type=Path, help="Read-only EVERT release inputs")
    p.add_argument("--out", required=True, type=Path, help="New directory with an existing parent")
    p.add_argument("--job", default=FOOD_CLEANUP)
    p.add_argument("--through", choices=["setup", "check", "validate"], default="setup")
    a = p.parse_args()
    out = a.out.resolve()
    job, config, pins = stage(a.inputs.resolve(), out, a.job)
    print(json.dumps(dict(output=str(out), job_id=a.job, task=job["task"], event=job["event"],
                          episode=job["episode"], input_sha256=pins)), flush=True)
    if a.through == "setup":
        return
    require(not sys.flags.optimize, "EVERT validation requires Python assertions.")
    deployed_fix = Path("/workspace/data_construction/rpcl_branch_controller_frame_fix.py")
    require(deployed_fix.read_bytes() == (CODE / deployed_fix.name).read_bytes(),
            "The frame transform imported by the worker differs from the archived helper.")

    def run(*args):
        subprocess.run([sys.executable, str(CODE / "evert_disturbance_pipeline_v2.py"),
                        "--root", str(out), *args], check=True)

    run("check", "--job", a.job)
    check = out / "checks" / (a.job + "_" + fingerprint(config)[:10]) / "RESULT.json"
    require(read(check)["status"] == "CPU_CONTINUITY_AND_GEOMETRY_PASS", f"Inspect {check}")
    if a.through == "check":
        return
    require(shutil.disk_usage(out).free >= config["reserve_gib"] * 1024**3, "Configured disk reserve unavailable.")
    run("generate", "--job", a.job)
    artifact = out / "samples" / job["family"] / a.job / "episode.hdf5"
    record = read(artifact.with_name("RESULT.json"))
    require(record["full_official_horizon"] and record["status"] in {"GENERATED_ONSET_VALID", "GENERATED_ONSET_UNKNOWN"},
            "Missing full-horizon generation receipt.")
    run("physical-readback", "--hdf5", str(artifact))
    proof = read(artifact.with_name("PHYSICAL_READBACK.json"))
    require(proof["status"] == "PHYSICAL_READBACK_PASS", "Readback requires review. See PHYSICAL_READBACK.json.")
    run("validate", "--hdf5", str(artifact))
    rows = read(out / (job["split"].lower() + "_manifest.json"))["sequences"]
    require(len(rows) == 1 and rows[0]["hdf5_path"] == str(artifact)
            and rows[0]["parent_source_id"] == job["parent"]
            and rows[0]["artifact_sha256"] == proof["artifact_sha256"] == record["hdf5_sha256"],
            "No matching admitted sequence. Inspect the onset and admission receipts.")
    print(json.dumps({"verified_manifest_row": rows[0]["episode_id"], "artifact_sha256": proof["artifact_sha256"]}))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
