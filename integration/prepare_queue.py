"""Prepare isolated queue inputs from the selected frozen jobs."""
import argparse
import json
from pathlib import Path

from replay_frozen import CASES
from rpcl_batch_orchestrator import fingerprint
from rpcl_generation_v2 import sha256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frozen-root', type=Path, required=True)
    parser.add_argument('--ledger', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--python-path', action='append', required=True)
    parser.add_argument('--wrapper-hashes', type=Path, required=True)
    parser.add_argument('--family', choices=('D1', 'D2', 'D3', 'D4'))
    args = parser.parse_args()
    checksums = json.loads(args.wrapper_hashes.read_text())
    jobs, launchers, trusted = {}, {}, []
    adapter = Path(__file__).resolve().with_name('launch_wrapper.py')
    for case, historical, directory, script in CASES:
        family = case.split("/", 1)[0]
        if args.family and family != args.family:
            continue
        base = args.frozen_root.resolve() / case
        spec = json.loads((base / historical / 'job.json').read_text())
        if spec['family'] != family:
            raise ValueError(f'{family}: FROZEN_JOB_FAMILY_MISMATCH')
        entry = base / directory / script
        if sha256(entry) != checksums[family]:
            raise ValueError(f'{family}: FROZEN_WRAPPER_CHANGED')
        trusted.append(fingerprint(spec['physical_contract']))
        spec['output'] = str(args.ledger.resolve() / family)
        spec['approved_archive'] = str(args.ledger.resolve() / 'unpublished' / family)
        jobs[family] = spec
        launchers[family] = {
            'path': str(adapter), 'sha256': sha256(adapter),
            'config': {'wrapper': str(entry), 'wrapper_sha256': checksums[family],
                       'python_paths': args.python_path},
        }
    args.output.mkdir(parents=True, exist_ok=False)
    files = {**jobs, 'launchers': launchers, 'trusted': trusted}
    for name, content in files.items():
        (args.output / f'{name}.json').write_text(json.dumps(content, indent=2) + '\n')


if __name__ == '__main__':
    main()
