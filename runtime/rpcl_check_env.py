"""Inspect the selected simulator environment without constructing a simulator."""
import argparse
import importlib
import inspect
import json
import os
from pathlib import Path
import shutil
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--output-parent", required=True, type=Path)
    args = parser.parse_args()
    report = {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "renderer": os.environ.get("MUJOCO_GL"),
        "ffmpeg": shutil.which("ffmpeg"),
        "assets_readable": args.assets.is_dir() and os.access(args.assets, os.R_OK | os.X_OK),
        "output_parent_writable": args.output_parent.is_dir()
        and os.access(args.output_parent, os.W_OK | os.X_OK),
        "modules": {},
        "errors": {},
    }
    for name in ("mujoco", "robosuite", "robocasa", "robosuite.environments.base",
                 "robocasa_lerobot_to_rpcl", "d3_collision_mesh_geometry"):
        try:
            module = importlib.import_module(name)
            report["modules"][name] = {
                "file": module.__file__, "version": getattr(module, "__version__", None),
            }
            if name == "robosuite.environments.base":
                report["load_model_on_init"] = (
                    "load_model_on_init" in inspect.signature(module.MujocoEnv).parameters
                )
        except Exception as error:
            report["errors"][name] = f"{type(error).__name__}: {error}"
    print(json.dumps(report, indent=2))
    return int(not all((not report["errors"], report.get("load_model_on_init"),
                        report["renderer"] == "egl", report["ffmpeg"],
                        report["assets_readable"], report["output_parent_writable"])))


if __name__ == "__main__":
    raise SystemExit(main())
