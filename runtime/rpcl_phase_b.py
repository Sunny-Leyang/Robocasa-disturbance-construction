"""Offline admission, archival publication and accounting for RPCL Phase B."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

import h5py
import numpy as np

from rpcl_generation_v2 import FAMILIES, VERSION, annotations, sha256, subtask_span, verify_source
from rpcl_pi import FAMILIES as FAMILY_CODES, K, endpoints, validate
from rpcl_v2_artifacts import FRAME_KEYS, TRANSITION_KEYS, metadata

GATES = ('source', 'stage', 'injection', 'physical_rollout', 'artifact', 'qa')
ARTIFACTS = ('full.hdf5', 'window.hdf5', 'pi.json', 'telemetry.json')


def preflight_space(root, additional_bytes, low_watermark_bytes):
    if additional_bytes < 0 or low_watermark_bytes < 0:
        raise ValueError('INVALID_SPACE_BUDGET')
    if shutil.disk_usage(root).free < additional_bytes + low_watermark_bytes:
        raise OSError('RPCL_LOW_WATERMARK')


def parent_source_id(pin):
    identity = [pin['official_registry_path'], pin['episode_index']]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def validate_native(cert, pin, event, state_digest, segment):
    first, margin = cert['first_native_contact_frame'], cert['margin_frames']
    if ((pin['domain'], pin['kind']) != ('pretrain', 'composite')
            or cert['status'] != 'NATIVE_PRECONTACT_CERTIFIED'
            or cert['source_root'] != pin['root']
            or cert['source_episode_index'] != pin['episode_index']
            or cert['source_parquet_sha256'] != pin['files'][pin['parquet']]
            or cert['source_event_state_sha256'] != state_digest
            or cert['intervention_frame'] != event
            or margin < 1 or event != first - margin
            or not segment[0] <= event < first < segment[1]):
        raise ValueError('NATIVE_CERTIFICATE_BINDING')


def _read(path):
    return json.loads(path.read_text())


def inspect_bundle(root, approved_receipt_sha256, source_root, episode, catalog, registry):
    """Receipt digest must come from an independent, trusted approval channel."""
    root = Path(root)
    receipt_path = root / 'qa.json'
    if sha256(receipt_path) != approved_receipt_sha256:
        raise ValueError('UNAPPROVED_RECEIPT')
    receipt = _read(receipt_path)
    if (receipt['schema_version'] != 'rpcl-admission/1.0'
            or receipt['policy_version'] != VERSION
            or receipt['status'] != 'HUMAN_QA_APPROVED' or not receipt['reviewer']
            or set(receipt['gates']) != set(GATES)
            or any(receipt['gates'][gate]['passed'] is not True
                   or not receipt['gates'][gate]['evidence'] for gate in GATES)):
        raise ValueError('SIX_GATES_REQUIRED')
    hashes = {name: sha256(root / name) for name in ARTIFACTS}
    if receipt['artifact_sha256'] != hashes:
        raise ValueError('ARTIFACT_HASH_MISMATCH')
    pin = verify_source(source_root, episode, catalog, registry)
    parent = parent_source_id(pin)
    if (receipt['parent_source_id'] != parent
            or receipt['catalog_sha256'] != pin['catalog_sha256']
            or receipt['split'] not in ('train', 'val', 'test')
            or not receipt['execution_id'] or not receipt['rollout_id']):
        raise ValueError('SOURCE_OR_EXECUTION_IDENTITY')
    with h5py.File(root / 'full.hdf5', 'r') as full, h5py.File(root / 'window.hdf5', 'r') as window:
        md, wm = metadata(full), metadata(window)
        v2 = md['generation_protocol_v2']
        plan = v2['plan']
        family = plan['family']
        allowed = dict(FAMILIES.values())[family]
        event = plan['event_transition']
        a, b = plan['frame_start'], plan['frame_end_exclusive']
        n = len(full['rgb'])
        sub_start, sub_end = plan['subtask_start'], plan['subtask_end_exclusive']
        if (v2['version'] != VERSION or md.get('source_event_window') or v2['full_rollout_required'] is not True
                or (v2.get('execution_id') is not None
                    and v2['execution_id'] != receipt['execution_id'])
                or md['event']['event_kind'] != 'disturbance'
                or md['episode_id'] != receipt['rollout_id'] or family != receipt['family']
                or md['event']['intervention_frame'] != event or receipt['event_transition'] != event
                or v2['injection_transition'] != event or plan['official_stage'] not in allowed
                or not 0 <= sub_start <= a <= event < event + 1 < b <= sub_end <= n
                or b - a < 9):
            raise ValueError('FULL_EVENT_OR_STAGE')
        for key in ('root', 'episode_index', 'catalog_sha256', 'files'):
            if v2['provenance'][key] != pin[key]:
                raise ValueError('FULL_SOURCE_BINDING')
        if family == 'D1':
            state_path = Path(pin['root']) / f'extras/episode_{episode:06d}/states.npz'
            with np.load(state_path, allow_pickle=False) as data:
                state_digest = hashlib.sha256(data['states'][event].tobytes()).hexdigest()
            validate_native(v2['native_contact'], pin, event, state_digest, (sub_start, sub_end))
        import pandas as pd
        source = pd.read_parquet(Path(pin['root']) / pin['parquet'], columns=[
            'subtask_idx', 'annotation.human.subtask_name', 'annotation.human.subtask_stage'])
        stages, names, ids = annotations(Path(pin['root']), source)
        if (len(stages) != n or subtask_span(stages, names, ids, event) != (sub_start, sub_end)
                or stages[event] != plan['official_stage'] or names[event] != plan['official_subtask_name']
                or not np.array_equal(full['subtask_idx'][:], source['subtask_idx'].to_numpy())
                or not np.array_equal(full['annotation.human.subtask_stage'][:],
                                      source['annotation.human.subtask_stage'].to_numpy())):
            raise ValueError('OFFICIAL_SUBTASK_BINDING')
        mapping = wm['source_event_window']
        if (mapping['full_sha256'] != hashes['full.hdf5']
                or mapping['source_frame_start_inclusive'] != a
                or mapping['source_frame_end_exclusive'] != b
                or wm['event']['intervention_frame'] != event - a):
            raise ValueError('WINDOW_MAPPING')
        for key in ('rgb', 'state', 'action', 'timestamps', 'embodied_state'):
            if key not in full:
                raise ValueError('REQUIRED_FULL_DATASET:' + key)
        for key in (FRAME_KEYS | TRANSITION_KEYS | {'annotation.human.subtask_name'}) & set(full):
            frames = key not in TRANSITION_KEYS
            count = b - a - int(not frames)
            if len(full[key]) != n - int(not frames) or len(window[key]) != count:
                raise ValueError('ARTIFACT_LENGTH:' + key)
            for i in range(count):
                if not np.array_equal(full[key][a + i], window[key][i]):
                    raise ValueError('ARTIFACT_SLICE:' + key)
        times = full['timestamps'][:].reshape(-1)
        if not np.isfinite(times).all() or not (np.diff(times) > 0).all():
            raise ValueError('FULL_CLOCK')
        for key in ('state', 'action', 'embodied_state'):
            if not np.isfinite(full[key][:]).all():
                raise ValueError('NONFINITE_ROLLOUT:' + key)
    pi = _read(root / 'pi.json')
    telemetry = _read(root / 'telemetry.json')
    if pi['full_sha256'] != hashes['full.hdf5'] or pi['telemetry_sha256'] != hashes['telemetry.json']:
        raise ValueError('PI_ARTIFACT_BINDING')
    if not telemetry.get('clock') or not telemetry.get('coordinate_frames'):
        raise ValueError('TELEMETRY_REFERENCE')
    samples = telemetry['samples']
    if len(samples) != n:
        raise ValueError('TELEMETRY_FRAME_COUNT')
    from rpcl_pi import TelemetryRecorder
    recorder = TelemetryRecorder(telemetry['clock'], telemetry['coordinate_frames'])
    for sample in samples:
        recorder.append(sample['time'], **{k: v for k, v in sample.items() if k != 'time'})
    if v2.get('execution_id') is not None:
        if md['replay']['mode'] != 'single_initial_reset_then_open_loop':
            raise ValueError('FULL_EXECUTION_MODE')
        sim_times = [sample['interaction']['sim_time'] for sample in samples]
        if (any(sample['reset'] is not (i == 0) for i, sample in enumerate(samples))
                or any(sample['interaction']['frame'] != i for i, sample in enumerate(samples))
                or not np.isfinite(sim_times).all() or not (np.diff(sim_times) > 0).all()):
            raise ValueError('FULL_EXECUTION_CONTINUITY_EVIDENCE')
    rows = validate(pi, n)
    planned = endpoints(rows, a, b)
    return {**receipt, 'eligible_pi_endpoints': sum(w['eligible'] for w in planned),
            'sampled_positive_endpoints': sum(w['eligible'] and w['target'] == 1 for w in planned),
            'reachable_positive_endpoints': sum(r['physical_inconsistency_raw'] == 1
                                                for r in rows[a + K - 1:b - 1]),
            'full_sha256': hashes['full.hdf5'], 'transitions': len(rows),
            'confirmed_positive': sum(r['physical_inconsistency_raw'] == 1 for r in rows),
            'confirmed_negative': sum(r['physical_inconsistency_raw'] == 0 for r in rows)}


def publish_bundle(source, destination, low_watermark_bytes, *, synthetic=False, qa_release=False, artifact_paths=None, resume=False, **validation):
    """Archive a completed, independently approved bundle without starting generation."""
    if not synthetic and not qa_release:
        raise PermissionError('PRODUCTION_GATE_CLOSED')
    source, destination = Path(source), Path(destination)
    files = (*ARTIFACTS, 'qa.json')
    paths = ({name: source / name for name in files} if artifact_paths is None
             else {name: Path(path) for name, path in artifact_paths.items()})
    if set(paths) != set(files):
        raise ValueError('ARCHIVE_ARTIFACT_SET')
    def verify_archive(directory):
        result = inspect_bundle(directory, **validation)
        if not synthetic:
            with h5py.File(directory / 'full.hdf5', 'r') as full:
                execution = metadata(full)['generation_protocol_v2']
            if not execution.get('execution_id') or not execution.get('test_contract_sha256'):
                raise ValueError('REAL_EXECUTION_EVIDENCE_REQUIRED')
        return result

    root = destination.parent
    with (root / '.rpcl-publish.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.lexists(destination):
            if not resume or destination.is_symlink() or not destination.is_dir():
                raise FileExistsError(destination)
            # A crash after rename can leave a complete commit without a return value.
            committed = verify_archive(destination)
            sync_directory(root)
            return committed
        preflight_space(root, sum(paths[name].stat().st_size for name in files),
                        low_watermark_bytes)
        # Failed staging stays private and leaves the original full intact.
        staged = Path(tempfile.mkdtemp(prefix='.rpcl-staged-', dir=root))
        for name in files:
            size = paths[name].stat().st_size
            preflight_space(root, size, low_watermark_bytes)
            with paths[name].open('rb') as src, (staged / name).open('xb') as dst:
                while block := src.read(1024 * 1024):
                    preflight_space(root, len(block), low_watermark_bytes)
                    dst.write(block)
                dst.flush()
                os.fsync(dst.fileno())
        result = verify_archive(staged)
        preflight_space(root, 0, low_watermark_bytes)
        sync_directory(staged)
        staged.rename(destination)
        sync_directory(root)
        committed = verify_archive(destination)
        if result != committed:
            raise ValueError('ARCHIVE_REOPEN_MISMATCH')
        return committed


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def coverage(accepted):
    """Consume verified admission results, not self-reported attempt metadata."""
    stats = {family: dict(episodes=0, positive_episodes=0, transitions=0,
                          positive=0, negative=0, unknown=0,
                          eligible_pi_endpoints=0, sampled_positive_endpoints=0,
                          reachable_positive_endpoints=0) for family in FAMILY_CODES}
    seen_ids, seen_hashes, executions = set(), set(), set()
    parents = {}
    source_sets = {family: set() for family in FAMILY_CODES}
    for row in accepted:
        rid, digest, execution = row['rollout_id'], row['full_sha256'], row['execution_id']
        if rid in seen_ids or digest in seen_hashes or execution in executions:
            raise ValueError('DUPLICATE_ROLLOUT_OR_EXECUTION')
        seen_ids.add(rid)
        seen_hashes.add(digest)
        executions.add(execution)
        parent, split = row['parent_source_id'], row['split']
        if parents.setdefault(parent, split) != split:
            raise ValueError('PARENT_SOURCE_SPLIT_LEAKAGE')
        family = row['family']
        source_sets[family].add(parent)
        s = stats[family]
        s['episodes'] += 1
        s['positive_episodes'] += row['confirmed_positive'] > 0
        s['transitions'] += row['transitions']
        s['positive'] += row['confirmed_positive']
        s['negative'] += row['confirmed_negative']
        for field in ('eligible_pi_endpoints', 'sampled_positive_endpoints', 'reachable_positive_endpoints'):
            s[field] += row[field]
    for family, s in stats.items():
        s['unknown'] = s['transitions'] - s['positive'] - s['negative']
        s['unique_source_episodes'] = len(source_sets[family])
        s['remaining_to_200'] = max(0, 200 - s['episodes'])
        s['pi_episode_coverage'] = s['positive_episodes'] / s['episodes'] if s['episodes'] else None
        s['pi_transition_coverage'] = s['positive'] / s['transitions'] if s['transitions'] else None
        valid = s['positive'] + s['negative']
        s['pi_evidence_valid_positive_rate'] = s['positive'] / valid if valid else None
    return stats
