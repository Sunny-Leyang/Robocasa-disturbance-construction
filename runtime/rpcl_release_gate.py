"""Read-only Disturbance training-release gate; no simulation or Ledger writes."""
import argparse
import json
from pathlib import Path

from disturbance_release_contract_v1 import validate_release, validate_split_consistency


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifests', nargs='+', type=Path,
                        help='Versioned additive metadata from rpcl-inspect-disturbance')
    args = parser.parse_args()
    manifests = [json.loads(p.read_text()) for p in args.manifests]
    # A stored positive result is not authoritative: recompute the gate every run.
    checks = [validate_release(m) for m in manifests]
    split = validate_split_consistency([m.get('identity', {}) for m in manifests])
    eligible = all(c['eligible'] for c in checks) and split['release_ready']
    print(json.dumps({'status': 'ELIGIBLE_METADATA' if eligible else 'BLOCKED',
                      'training_release_eligible': eligible,
                      'manifests': [{'path': str(p), **c} for p, c in zip(args.manifests, checks)],
                      'global_split_check': split,
                      'independent_physical_readback_or_scientific_approval_performed': False},
                     ensure_ascii=False, indent=2))
    return 0 if eligible else 2


if __name__ == '__main__':
    raise SystemExit(main())
