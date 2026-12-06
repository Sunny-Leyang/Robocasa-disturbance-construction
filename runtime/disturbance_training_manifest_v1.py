"""Read-only opt-in gate for FUTURE approved Disturbance training manifests.

No current Loader/config is modified. This checks versioned sample sidecars before
an audited Loader may consume their approved labels; it does not convert legacy
labels, implement a new label protocol, or itself train/load model tensors.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from disturbance_release_contract_v1 import VERSION, validate_release, validate_split_consistency


def guard_disturbance_manifest(manifest_path, *, approved_protocol_sha256):
    """Return checked entries or fail closed, never infer approval from old labels.

    The protocol SHA must come from the separately approved training configuration.
    Full SHA values are bindings, not freshly rehashed multi-GB trajectory bytes.
    Small release sidecars are independently read and SHA-checked here.
    """
    path = Path(manifest_path).resolve()
    if (not isinstance(approved_protocol_sha256, str) or len(approved_protocol_sha256) != 64
            or any(c not in "0123456789abcdef" for c in approved_protocol_sha256.lower())):
        raise ValueError("EXPLICIT_APPROVED_SUPERVISION_PROTOCOL_SHA_REQUIRED")
    document = json.loads(path.read_text())
    entries = document if isinstance(document, list) else document.get("samples", [])
    if not entries:
        raise ValueError("NO_DISTURBANCE_TRAINING_ENTRIES")
    identities, checked = [], []
    for entry in entries:
        evidence_path = entry.get("disturbance_release_sidecar")
        expected_sha = entry.get("disturbance_release_sha256")
        if not evidence_path or not expected_sha:
            raise ValueError("PER_SAMPLE_APPROVED_RELEASE_SIDECAR_REQUIRED")
        evidence_path = Path(evidence_path)
        if not evidence_path.is_absolute(): evidence_path = path.parent / evidence_path
        if evidence_path.stat().st_size > 8 * 1024 ** 2:
            raise ValueError("RELEASE_METADATA_OVERSIZE_NOT_A_SMALL_SIDECAR")
        data = evidence_path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected_sha:
            raise ValueError("RELEASE_SIDECAR_SHA_MISMATCH")
        evidence = json.loads(data)
        if evidence.get("schema") != VERSION:
            raise ValueError("UNRECOGNIZED_RELEASE_CONTRACT_SCHEMA")
        check = validate_release(evidence)
        if not check["eligible"]:
            raise ValueError("DISTURBANCE_TRAINING_RELEASE_BLOCKED:" + ",".join(check["blockers"]))
        identity = evidence["identity"]
        for key in ("execution_id", "task", "family", "canonical_parent", "full_sha256", "split"):
            actual, expected = entry.get(key), identity.get(key)
            if key == "split": actual, expected = str(actual).upper(), str(expected).upper()
            if actual != expected:
                raise ValueError("MANIFEST_SIDECAR_IDENTITY_MISMATCH:" + key)
        protocol = evidence["supervision"].get("approved_protocol") or {}
        if protocol.get("sha256") != approved_protocol_sha256:
            raise ValueError("TRAINING_CONFIG_PROTOCOL_SHA_MISMATCH")
        if evidence["supervision"].get("label_origin") in {"legacy_fixed_interval", "boundary_clipped_legacy"}:
            raise ValueError("LEGACY_ARRAYS_ARE_NOT_APPROVED_TARGETS")
        identities.append(identity)
        checked.append(dict(entry, checked_release_sidecar=str(evidence_path.resolve()),
                            validated_supervision_protocol_sha256=approved_protocol_sha256))
    split = validate_split_consistency(identities)
    if not split["release_ready"]:
        raise ValueError("GLOBAL_TASK_PARENT_SPLIT_NOT_RELEASE_READY:" + json.dumps(split))
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--approved-protocol-sha256", required=True)
    args = parser.parse_args()
    try:
        checked = guard_disturbance_manifest(args.manifest,
                    approved_protocol_sha256=args.approved_protocol_sha256)
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(json.dumps({"status": "BLOCKED", "reason": str(error),
                          "training_started": False, "current_loader_modified": False}))
        return 2
    print(json.dumps({"status": "METADATA_GATE_PASS", "samples": len(checked),
                      "training_started": False, "current_loader_modified": False,
                      "approved_label_mask_loader_still_requires_independent_validation": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
