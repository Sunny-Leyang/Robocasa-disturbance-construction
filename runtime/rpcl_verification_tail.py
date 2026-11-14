"""Bridge to the original, release-pinned Verification Head label builder."""
import numpy as np

PROTOCOL = 'original_subtask_tail4_target_v1'


def verification_tail(protocol, subtask_idx):
    if protocol != PROTOCOL:
        raise ValueError('UNKNOWN_VERIFICATION_PROTOCOL')
    from build_stage_b_labels import LabelSpec, _make_labels

    spec = LabelSpec(verification_mode='subtask_tail', verification_tail_transitions=4)
    return _make_labels(len(subtask_idx), spec, subtask_idx)[1]


def validate_verification_tail(protocol, full):
    from build_stage_b_labels import VERIFICATION_KEYS

    expected = verification_tail(protocol, full['subtask_idx'][:])
    if any(not np.array_equal(full[key][:], expected) for key in VERIFICATION_KEYS):
        raise ValueError('ORIGINAL_VERIFICATION_TAIL_ALIGNMENT')
