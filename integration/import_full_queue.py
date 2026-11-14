"""Admit completed real rollouts to an isolated ledger and verify downstream stages."""
import argparse
import json
from pathlib import Path
import shutil

from rpcl_batch_orchestrator import (
    Ledger, STAGES, admit_frozen, advance_frozen,
    stage_outputs, validate_rollout,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("fulls", type=Path, nargs="+")
    parser.add_argument("--frozen-job", type=Path)
    parser.add_argument("--trusted-contract-sha256", action="append", required=True)
    args = parser.parse_args()
    if args.frozen_job and len(args.fulls) != 1:
        parser.error("--frozen-job applies to one full")
    ledger = Ledger(args.ledger)
    failed = False
    for original in args.fulls:
        try:
            spec = json.loads((original / "job.json").read_text())
            trusted = set(args.trusted_contract_sha256)
            if args.frozen_job:
                frozen = json.loads(args.frozen_job.read_text())
                actual = spec["execution"]
                expected = frozen["execution"]
                # The D2 wrapper needs one extra lookup for the byte-identical local policy.
                extra = set(actual["runtime_files"]) - set(expected["runtime_files"])
                if len(extra) > 1:
                    raise ValueError("UNEXPECTED_RUNTIME_ALIASES")
                for alias in extra:
                    path = Path(alias)
                    if (path != original.parent / "full_runtime_v1" / "rpcl_v2_policy.json"
                            or actual["runtime_files"][alias] not in expected["runtime_files"].values()):
                        raise ValueError("UNEXPECTED_RUNTIME_ALIAS")
                actual["runtime_files"] = {key: val for key, val in actual["runtime_files"].items()
                                           if key not in extra}
                normalized = dict(spec, output=frozen["output"], approved_archive=frozen["approved_archive"])
                if normalized != frozen:
                    raise ValueError("REPLAY_JOB_DIFFERS_FROM_FROZEN_JOB")
            spec["output"] = str(ledger.root / spec["family"])
            spec["approved_archive"] = str(ledger.root / "unpublished" / spec["family"])

            def admit(candidate):
                return admit_frozen(candidate, trusted)

            def import_rollout(candidate, directory, done, lease):
                source = stage_outputs("rollout", original, candidate)
                target = stage_outputs("rollout", directory, candidate)
                for key, file in target.items():
                    file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source[key], file)
                return target, {"operation": "import_existing_rollout"}

            job = ledger.register(spec, admit=admit)
            ledger.advance(job, "rollout", admit=admit, execute=import_rollout,
                           recover=lambda candidate, directory, done:
                               stage_outputs("rollout", directory, candidate)
                               if all(p.is_file() for p in stage_outputs("rollout", directory, candidate).values())
                               else None,
                           validate=validate_rollout, max_attempts=1)
            for stage in STAGES[1:]:
                advance_frozen(ledger, job, stage, trusted_contracts=trusted, max_attempts=1)
            checked = Ledger(args.ledger).checked_completed(job)
            if set(checked) != set(STAGES):
                raise ValueError("INCOMPLETE_QUEUE_JOB")
            print(spec["family"], "PASS", job, flush=True)
        except Exception as error:
            failed = True
            print(original, "FAIL", type(error).__name__, str(error), flush=True)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
