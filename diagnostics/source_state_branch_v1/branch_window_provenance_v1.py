"""Experimental suffix provenance gate; no production contract or labels created.

A recorded prefix reference is not a simulated prefix. Only windows wholly in
one branch execution can pass this gate; existing clock/subtask gates also apply.
"""
from rpcl_window_context_v1 import validate_window_context


def validate_branch_windows(context, provenance):
    def need(value, reason):
        if not value:
            raise ValueError(reason)

    need(isinstance(context, dict), 'BRANCH_WINDOW_CONTEXT_REQUIRED')
    need(isinstance(provenance, dict), 'BRANCH_PROVENANCE_REQUIRED')
    need(provenance.get('schema') == 'RPCL_EXPERIMENTAL_BRANCH_PROVENANCE/1',
         'EXPERIMENTAL_BRANCH_SCHEMA_REQUIRED')
    need(provenance.get('execution_mode') == 'SOURCE_STATE_BRANCH'
         and provenance.get('artifact_kind') == 'SIMULATED_SUFFIX'
         and provenance.get('historical_prefix_simulated') is False,
         'BRANCH_SUFFIX_CANNOT_CLAIM_GENUINE_FULL')
    event = provenance.get('simulation_start_source_frame')
    need(type(event) is int and event > 0, 'MID_EPISODE_BRANCH_POINT_REQUIRED')
    need(provenance.get('seam_after_source_frame') == event - 1,
         'EXPLICIT_REFERENCE_SEAM_REQUIRED')
    execution = provenance.get('execution_id')
    need(isinstance(execution, str) and execution.strip(), 'BRANCH_EXECUTION_REQUIRED')
    for key in ['canonical_parent', 'source_mapping_sha256']:
        value = provenance.get(key)
        need(isinstance(value, str) and len(value) == 64
             and all(c in '0123456789abcdef' for c in value), 'BRANCH_BINDING_REQUIRED')
        need(context.get(key) == value, 'BRANCH_CONTEXT_BINDING_CHANGED')
    need(context.get('execution_id') == execution, 'BRANCH_EXECUTION_CHANGED')
    realized = validate_window_context(context)
    for frame in context['frames']:
        source_frame = frame.get('source_frame')
        need(type(source_frame) is int and source_frame >= 0, 'BRANCH_SOURCE_FRAME_REQUIRED')
        origin = frame.get('execution_origin')
        need(origin in ['OFFICIAL_PREFIX_REFERENCE', 'SIMULATED_BRANCH'],
             'FRAME_EXECUTION_ORIGIN_REQUIRED')
        need((origin == 'OFFICIAL_PREFIX_REFERENCE' and source_frame < event)
             or (origin == 'SIMULATED_BRANCH' and source_frame >= event),
             'FRAME_ORIGIN_WRONG_SIDE_OF_SEAM')
        if origin == 'SIMULATED_BRANCH':
            need(frame.get('branch_execution_id') == execution,
                 'FRAME_BELONGS_TO_ANOTHER_BRANCH')
    for window in context['windows']:
        origins = {f['execution_origin'] for f in
                   context['frames'][window['start']:window['end'] + 1]}
        need(len(origins) == 1, 'WINDOW_CROSSES_REFERENCE_BRANCH_SEAM')
        need(origins == {'SIMULATED_BRANCH'}, 'REFERENCE_PREFIX_IS_NOT_BRANCH_EXECUTION')
    return {'status': 'EXPERIMENTAL_BRANCH_WINDOW_PROVENANCE_PASS',
            'windows': realized['windows'], 'genuine_full': False,
            'labels_created': False, 'release_granted': False}
