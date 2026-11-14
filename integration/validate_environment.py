"""Check the observed simulator dependency versions before running a queue."""
import importlib.metadata
import json
from pathlib import Path
import sys


def main():
    lock = json.loads(Path(__file__).with_name("environment.json").read_text())
    observed = {"python": ".".join(map(str, sys.version_info[:3]))}
    for name in lock["packages"]:
        observed[name] = importlib.metadata.version(name)
    expected = {"python": lock["python"], **lock["packages"]}
    if observed != expected:
        raise SystemExit(f"Simulator version mismatch: expected {expected}, found {observed}")


if __name__ == "__main__":
    main()
