"""Run the original FoodCleanup worked recipe, or select a job with --job."""
import argparse
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from generate import run_recipe


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--job", default="a1bc3eb4585b0046e715cf160885d1a91cb17a810fab3813f47e9e53a54f6c92")
    parser.add_argument("--through", choices=["setup", "check", "validate"], default="setup")
    args = parser.parse_args()
    run_recipe(args.inputs, args.out, args.job, args.through)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
