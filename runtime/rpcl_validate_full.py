"""Read-only command for the existing RPCL v2 HDF5 validator."""
import argparse
import json

from rpcl_v2_artifacts import validated_contract


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("full", help="Path to the genuine full HDF5")
    parser.add_argument(
        "--evidence-only", action="store_true",
        help="Check recorded execution evidence without requiring the acceptance receipt",
    )
    args = parser.parse_args()
    metadata, digest, receipt_digest = validated_contract(
        args.full, evidence_only=args.evidence_only,
    )
    print(json.dumps({
        "status": "PASS",
        "mode": "evidence-only" if args.evidence_only else "acceptance-receipt",
        "full_sha256": digest,
        "acceptance_receipt_sha256": receipt_digest,
        "plan": metadata["generation_protocol_v2"]["plan"],
    }, indent=2))


if __name__ == "__main__":
    main()
