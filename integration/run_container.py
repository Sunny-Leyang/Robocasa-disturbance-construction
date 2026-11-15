"""Run the EGL queue with explicit host directories and a fresh output root."""
import argparse
import json
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--family", choices=("D1", "D2", "D3", "D4"))
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    output = Path(config["output"]).resolve()
    resume = config.get("resume", False)
    output.mkdir(parents=True, exist_ok=resume)
    command = [
        "docker", "run", "--rm", "--network", "none", "--read-only",
        "--cap-drop", "ALL", "--tmpfs", "/tmp:rw,size=512m",
        "--cpus", "4", "--memory", "6g", "--memory-swap", "6g",
        "--gpus", f"device={config['gpu']}",
    ]
    for key, value in {
        "NVIDIA_DRIVER_CAPABILITIES": "compute,utility,graphics",
        "XDG_CACHE_HOME": "/tmp", "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1",
        "WRAPPER_HASHES": "/wrapper-hashes.json",
        "RPCL_RESUME": "1" if resume else "0",
    }.items():
        command.extend(("--env", f"{key}={value}"))
    if args.family:
        command.extend(("--env", f"RPCL_FAMILY={args.family}"))
    mounts = dict(config["readonly_mounts"])
    if any(not Path(target).is_absolute() or "," in target
           or Path(target).is_relative_to("/isolated") for target in mounts):
        parser.error("read-only mount targets must be absolute and outside /isolated")
    if "/wrapper-hashes.json" not in mounts or "/model-input" not in mounts:
        parser.error("provide /wrapper-hashes.json and /model-input mounts")
    for target, source in mounts.items():
        source = Path(source).absolute()
        command.extend(("--mount", f"type=bind,src={source},dst={target},readonly"))
    models = output / "models"
    models.mkdir(exist_ok=resume)
    for source, target in [(output, "/isolated"),
                           (models, "/workspace/robocasa/robocasa/models")]:
        command.extend(("--mount", f"type=bind,src={source},dst={target}"))
    return subprocess.call([*command, config["image"]])


if __name__ == "__main__":
    raise SystemExit(main())
