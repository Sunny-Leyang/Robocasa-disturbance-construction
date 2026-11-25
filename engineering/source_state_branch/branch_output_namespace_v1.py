"""Reject incorrectly bound future branch outputs before physical execution."""
from pathlib import Path

OUTPUT_ROOT = Path('/data/rpcl/newest_disturbance_data')

def validate_output_namespace(job, spec, *, root=OUTPUT_ROOT):
    family = job['family']
    if family not in ('D1', 'D2', 'D3', 'D4'):
        raise ValueError('UNKNOWN_OUTPUT_FAMILY')
    if any(job[k] != spec[k] for k in ('family', 'task', 'episode', 'event')):
        raise ValueError('JOB_SPEC_IDENTITY_MISMATCH')
    if job['source']['task'] != job['task'] or job['physical_contract']['family'] != family:
        raise ValueError('SOURCE_OR_PHYSICAL_FAMILY_MISMATCH')
    output = Path(job['output'])
    expected = Path(root).resolve() / family
    # Resolving existing ancestors also rejects symlink escapes. Reject lexical
    # traversal even if it resolves back inside the approved family namespace.
    if not output.is_absolute() or '..' in output.parts:
        raise ValueError('NONCANONICAL_OUTPUT_PATH')
    resolved = output.resolve()
    if not resolved.is_relative_to(expected) or resolved == expected:
        raise ValueError('OUTPUT_FAMILY_NAMESPACE_MISMATCH')
    return resolved
