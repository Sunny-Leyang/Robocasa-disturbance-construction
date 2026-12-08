"""List available EVERT recipes or generate a trajectory from one recipe."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

CODE = Path(__file__).resolve().parents[1] / "evert"
sys.path.insert(0, str(CODE))
from evert_disturbance_v2.common import SCHEMA, fingerprint


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def stage(inputs, out, job_id, *, by_task=False):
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
    if by_task:
        task = job["task"]
        require(task not in {"", ".", ".."} and Path(task).name == task, "Invalid task directory name.")
        task_dir = out / task
        require(task_dir.resolve() == task_dir and not task_dir.is_relative_to(inputs),
                "Task directory must remain within the output tree and outside the inputs.")
        run_dir = task_dir / job_id
        run_dir.mkdir(parents=True, exist_ok=False)
        out = run_dir / ".replay"
    out.mkdir(exist_ok=False)
    (out / "CONFIG.json").write_bytes(config)
    (out / "TASK_SPLIT.json").write_bytes(owners)
    (out / "QUEUE.json").write_text(json.dumps({"schema": SCHEMA, "jobs": jobs}) + "\n")
    input_files = {"CONFIG.json": config, "TASK_SPLIT.json": owners, "QUEUE.json": queue}
    pins = {name: hashlib.sha256(raw).hexdigest() for name, raw in input_files.items()}
    return out, job, json.loads(config), pins


def run_recipe(inputs, destination, job_id, through, *, by_task=False):
    out, job, config, pins = stage(inputs.resolve(), destination.resolve(), job_id, by_task=by_task)
    print(json.dumps(dict(output=str(out), job_id=job_id, task=job["task"], event=job["event"],
                          episode=job["episode"], input_sha256=pins)), flush=True)
    if through == "setup":
        return
    require(not sys.flags.optimize, "EVERT validation requires Python assertions.")

    def run(*args):
        subprocess.run([sys.executable, str(CODE / "evert_disturbance_pipeline_v2.py"),
                        "--root", str(out), *args], check=True)

    run("check", "--job", job_id)
    check = out / "checks" / (job_id + "_" + fingerprint(config)[:10]) / "RESULT.json"
    require(read(check)["status"] == "CPU_CONTINUITY_AND_GEOMETRY_PASS", f"Inspect {check}")
    if through == "check":
        return
    require(shutil.disk_usage(out).free >= config["reserve_gib"] * 1024**3, "Configured disk reserve unavailable.")
    run("generate", "--job", job_id)
    artifact = out / "samples" / job["family"] / job_id / "episode.hdf5"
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
    if by_task:
        publish_task_files(out, artifact)
    print(json.dumps({"verified_manifest_row": rows[0]["episode_id"], "artifact_sha256": proof["artifact_sha256"]}))


def publish_task_files(work, artifact):
    files = [artifact, artifact.with_name("RESULT.json"), artifact.with_name("PHYSICAL_READBACK.json"),
             work / "train_manifest.json", work / "val_manifest.json"]
    for source in files:
        require(source.is_file(), f"Missing validated output file: {source}")
    for source in files:
        (work.parent / source.name).symlink_to(source.relative_to(work.parent))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True, help="Release containing CONFIG, QUEUE and TASK_SPLIT")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--list", action="store_true", help="List available recipes as tab-separated fields")
    action.add_argument("--job", help="Full job ID selected from --list")
    parser.add_argument("--task", help="Show recipes for this exact task name with --list")
    parser.add_argument("--out-root", type=Path, default=Path("outputs"))
    parser.add_argument("--through", choices=["setup", "check", "validate"], default="setup")
    args = parser.parse_args()
    if args.task and not args.list:
        parser.error("--task filters --list; use --job to replay a selected recipe.")
    if args.list:
        keys = ("task", "family", "split", "episode", "event", "id")
        print("task", "family", "split", "episode", "event", "job_id", sep="\t")
        jobs = read(args.inputs / "QUEUE.json")["jobs"]
        if args.task:
            jobs = [job for job in jobs if job["task"] == args.task]
        for job in sorted(jobs, key=lambda j: (j["task"], j["episode"], j["event"], j["id"])):
            print(*(job[k] for k in keys), sep="\t")
        return
    run_recipe(args.inputs, args.out_root, args.job, args.through, by_task=True)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
