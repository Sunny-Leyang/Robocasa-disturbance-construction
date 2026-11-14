"""Run reviewed frozen jobs in an isolated local ledger."""
import argparse
from functools import partial
import json
from pathlib import Path

from rpcl_batch_orchestrator import Ledger, STAGES, admit_frozen, advance_frozen


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "full", "queue"))
    parser.add_argument("--launchers", type=Path, help="Reviewed per-family wrapper configuration")
    parser.add_argument("--ledger", type=Path)
    parser.add_argument("--trusted-contracts", required=True, type=Path)
    parser.add_argument("--max-attempts", type=int, choices=(1, 2), default=1)
    parser.add_argument("jobs", nargs="+", type=Path)
    args = parser.parse_intermixed_args()
    if args.mode != "queue" and len(args.jobs) != 1:
        parser.error("check and full each require one job")
    if args.mode != "check":
        if args.ledger is None:
            parser.error("--ledger is required for execution")
        root = args.ledger.resolve()
        if root.is_relative_to("/data") or root.is_relative_to("/workspace"):
            parser.error("use a separate local ledger outside /data and /workspace")
    trusted = frozenset(json.loads(args.trusted_contracts.read_text()))
    admit = partial(admit_frozen, trusted_contracts=trusted)
    launchers = json.loads(args.launchers.read_text()) if args.launchers else None
    failed = False
    for file in args.jobs:
        try:
            spec = json.loads(file.read_text())
            if args.mode == "check":
                admit(spec)
                result = {"status": "ADMITTED"}
            else:
                output = Path(spec["output"]).resolve()
                if output == root or not output.is_relative_to(root):
                    raise ValueError("OUTPUT_OUTSIDE_LEDGER")
                launcher = launchers[spec["family"]] if launchers is not None else None
                if launcher is not None:
                    # Bind the execution adapter to the durable job identity.
                    spec["replay_launcher"] = launcher
                ledger = Ledger(root)
                job = ledger.register(spec, admit=admit)
                for stage in STAGES:
                    advance_frozen(ledger, job, stage, trusted_contracts=trusted,
                                   allow_real=True, max_attempts=args.max_attempts,
                                   launcher=launcher)
                if set(ledger.checked_completed(job)) != set(STAGES):
                    raise RuntimeError("INCOMPLETE_JOB")
                result = {"status": "PENDING_ARCHIVE", "job": job}
        except Exception as error:
            failed = True
            result = {"status": "FAILED", "error": str(error)}
        print(json.dumps({"input": str(file), **result}), flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
