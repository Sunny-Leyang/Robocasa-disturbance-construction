"""Read-only validation of genuine full rollouts and lossless contained extraction."""
import copy
import json
from pathlib import Path
import h5py
import numpy as np
from rpcl_generation_v2 import VERSION, sha256, plan_candidate

FRAME_KEYS = {'rgb', 'state', 'timestamps', 'next.done', 'next.reward', 'source_next.done',
              'source_next.reward', 'runtime_result_valid', 'subtask_idx', 'task_index',
              'annotation.human.subtask_stage', 'source_frame_index', 'source_native_time',
              'runtime_sim_time'}
from rpcl_native256_media_v1 import FRAME_DATASETS as NATIVE_MEDIA_FRAME_KEYS
FRAME_KEYS |= NATIVE_MEDIA_FRAME_KEYS
TRANSITION_KEYS = {'action', 'embodied_state', 'disturbance_label', 'disturbance_labels',
                  'verification_label', 'verification_labels', 'ready_to_verify_label', 'ready_to_verify_labels',
                  'disturbance_supervision_valid'}


def metadata(h):
    raw = h['metadata_json'][()]
    return json.loads(raw.decode() if isinstance(raw, bytes) else raw)


def validated_contract(path, *, evidence_only=False):
    path = Path(path).resolve()
    digest = sha256(path)
    acceptance = None
    acceptance_hash = None
    if not evidence_only:
        acceptance_path = path.with_suffix('.v2_validation.json')
        acceptance = json.loads(acceptance_path.read_text())
        if (acceptance.get('status') != 'PRODUCTION_VALIDATED'
                or acceptance.get('human_approval_status') != 'HUMAN_QA_APPROVED'
                or acceptance.get('full_sha256') != digest
                or Path(acceptance['full_path']).resolve() != path):
            raise ValueError('VALIDATED_FULL_IDENTITY_REQUIRED')
        acceptance_hash = sha256(acceptance_path)
    with h5py.File(path, 'r') as h:
        md = metadata(h)
        v2 = md['generation_protocol_v2']
        if v2.get('version') != VERSION or v2.get('full_rollout_required') is not True or md.get('source_event_window'):
            raise ValueError('GENUINE_V2_FULL_ROLLOUT_REQUIRED')
        p = v2['plan']; event = int(md['event']['intervention_frame'])
        if event != p['event_transition'] or event != v2['injection_transition']:
            raise ValueError('INJECTION_IDENTITY_MISMATCH')
        if evidence_only and (not v2.get('execution_id') or not v2.get('test_contract_sha256')):
            raise ValueError('REAL_EXECUTION_EVIDENCE_REQUIRED')
        if acceptance is not None and (acceptance.get('episode_id') != md['episode_id']
                                       or acceptance.get('event_transition') != event):
            raise ValueError('ACCEPTANCE_EVENT_IDENTITY_MISMATCH')
        n = len(h['rgb'])
        if n < 2 or len(h['disturbance_labels']) != n - 1:
            raise ValueError('MISALIGNED_LABELS')
        a, b = p['frame_start'], p['frame_end_exclusive']
        if not 0 <= p['subtask_start'] <= a <= event < event + 1 < b <= p['subtask_end_exclusive'] <= n:
            raise ValueError('WINDOW_CROSSES_OFFICIAL_SUBTASK')
        # Recorded full annotations must agree with the pre-simulation source run.
        ids = h['subtask_idx'][a:b]
        stages = h['annotation.human.subtask_stage'][a:b]
        if len(set(ids.reshape(-1))) != 1 or len(set(stages.reshape(-1))) != 1:
            raise ValueError('WINDOW_CROSSES_STORED_ANNOTATIONS')
        labels = h['disturbance_labels'][:].reshape(-1)
        if not np.isin(labels, [0, 1]).all():
            raise ValueError('INVALID_EVENT_LABELS')
        for key in ('state', 'action', 'embodied_state', 'timestamps', 'verification_labels'):
            if key not in h or not np.isfinite(h[key][:]).all():
                raise ValueError('INVALID_REQUIRED_DATASET:' + key)
        if not np.all(np.diff(h['timestamps'][:].reshape(-1)) > 0):
            raise ValueError('NONMONOTONIC_TIMESTAMPS')
        if 'runtime_result_valid' in h:
            valid = h['runtime_result_valid'][:]
            if valid.shape != (n,) or not valid[:-1].all() or valid[-1]:
                raise ValueError('RUNTIME_RESULT_VALIDITY_MISMATCH')
        if ('disturbance_supervision_valid' in h
                and h.attrs.get('disturbance_supervision_status') == 'PENDING_SCIENTIFIC_LABEL_PROTOCOL'
                and h['disturbance_supervision_valid'][:].any()):
            raise ValueError('PENDING_SUPERVISION_CANNOT_HAVE_VALID_LABELS')
        if 'native256_media_contract' in h.attrs:
            from rpcl_native256_media_v1 import validate_hdf5_native_media
            validate_hdf5_native_media(h,verify_pixels=True)
        for key, ds in h.items():
            if not isinstance(ds, h5py.Dataset): raise ValueError('UNSUPPORTED_GROUP:' + key)
            if ds.ndim:
                expected = n if key in FRAME_KEYS else n - 1 if key in TRANSITION_KEYS else None
                if expected is None or len(ds) != expected:
                    raise ValueError('UNCLASSIFIED_OR_MISALIGNED_DATASET:' + key)
    return md, digest, acceptance_hash


def extract_window(full_path, output_path, *, evidence_only=False):
    """Preserve the full byte-for-byte; create a new independent window and receipt.

    Does not label, simulate, authorize QA, delete, overwrite, or stitch.
    """
    full_path, output_path = Path(full_path).resolve(), Path(output_path).resolve()
    if output_path == full_path or output_path.exists(): raise FileExistsError(output_path)
    md, full_hash, acceptance_hash = validated_contract(full_path, evidence_only=evidence_only)
    p = md['generation_protocol_v2']['plan']; a, b = p['frame_start'], p['frame_end_exclusive']
    event = p['event_transition']; local = event - a
    mapping = {'version': VERSION, 'full_path': str(full_path), 'full_sha256': full_hash,
               'validation_record_sha256': acceptance_hash, 'full_episode_id': md['episode_id'],
               'source_hdf5': str(full_path), 'source_episode_id': md['episode_id'],
               'source_frame_start_inclusive': a, 'source_frame_end_exclusive': b,
               'source_frame_end_inclusive': b-1,
               'source_event_transition': event, 'window_event_transition': local,
               'full_rollout_required': True, 'evidence_only': evidence_only}
    cropped = copy.deepcopy(md)
    cropped['source_event_window'] = mapping
    cropped['event']['intervention_frame'] = local
    cropped['episode_id'] += f'__window_{a}_{b}'
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(full_path, 'r') as src, h5py.File(output_path, 'x') as dst:
        dst.attrs.update(src.attrs)
        dst.attrs['schema_version'] = 'rpcl_event_window_v2'
        for key, ds in src.items():
            value = (json.dumps(cropped).encode() if key == 'metadata_json' else
                     cropped['episode_id'] if key == 'episode_id' else
                     ds[a:b] if key in FRAME_KEYS else ds[a:b-1] if key in TRANSITION_KEYS else ds[()])
            out = dst.create_dataset(key, data=value, dtype=ds.dtype)
            out.attrs.update(ds.attrs)
    # Full and extracted values must remain identical; one RGB frame at a time.
    with h5py.File(full_path, 'r') as src, h5py.File(output_path, 'r') as dst:
        for key, ds in src.items():
            if key in FRAME_KEYS | TRANSITION_KEYS:
                count = b-a if key in FRAME_KEYS else b-a-1
                for i in range(count):
                    if not np.array_equal(ds[a+i], dst[key][i]): raise ValueError('SLICE_MISMATCH:' + key)
        if 'native256_media_contract' in dst.attrs:
            from rpcl_native256_media_v1 import validate_hdf5_native_media
            validate_hdf5_native_media(dst,verify_pixels=True)
    if sha256(full_path) != full_hash: raise ValueError('FULL_CHANGED_DURING_EXTRACTION')
    receipt = {**mapping, 'hdf5_path': str(output_path), 'window_sha256': sha256(output_path),
               'sequence_id': cropped['episode_id'], 'num_frames': b-a, 'num_transitions': b-a-1,
               'validation': 'pending_independent_qa' if evidence_only else 'passed', 'video_path': None}
    with output_path.with_suffix('.mapping.json').open('x') as f: json.dump(receipt, f, indent=2)
    return receipt
