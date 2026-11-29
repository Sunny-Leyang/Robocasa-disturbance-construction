"""Freeze a StackCans D4 Static request from Muse FK discovery.

Same directed-close template and gates as the original D4 preparers; the
only task-specific change is the annotation source: StackCans Parquet has
no subtask columns, so the emitted Static worker is patched (exact-count,
fail-closed) to expand the verified labeler segments instead of calling
annotations(). Every other gate (source hashes, event state, history
rejection, mesh sweep, visibility) remains the original worker's.
"""
import hashlib, json, sys
from pathlib import Path

CODE = Path('/data/rpcl/rpcl_task_admission_20261117_v1/code')
sys.path.insert(0, str(CODE))
import admission_discovery as common


def require(cond, reason):
    if not cond:
        raise ValueError(reason)


def emit(path, content):
    with path.open('x') as stream:
        json.dump(content, stream, indent=2, allow_nan=False); stream.write('\n')


def patch_static_worker(raw):
    old = "stages,names,ids=annotations(root,df)"
    require(raw.count(old) == 1, 'STACKCANS_STATIC_WORKER_TEMPLATE_CHANGED')
    new = ("segs=candidate['labeler_segments'];"
           "stages=[s['stage'] for s in segs for _ in range(s['start'],s['end_exclusive'])];"
           "names=[s['name'] for s in segs for _ in range(s['start'],s['end_exclusive'])];"
           "ids=[s['idx'] for s in segs for _ in range(s['start'],s['end_exclusive'])]")
    return raw.replace(old, new, 1)


def prepare(scan_path, fingerprint, output):
    import numpy as np
    import pyarrow.parquet as pq
    scan = common.read(scan_path)
    candidate, = [r for r in scan['candidates'] if r['proposal_fingerprint'] == fingerprint]
    require(candidate['validation_status'] == common.CANDIDATE_STATUS, 'STACKCANS_CANDIDATE_STATUS')
    pin = candidate['source_pin_draft']
    episode, event = candidate['source_episode'], candidate['candidate_event']['frame']
    root = Path(pin['root'])
    require((pin['task'], pin['domain'], pin['kind'], pin['episode_index']) ==
            ('StackCans', 'pretrain', 'composite', episode), 'STACKCANS_FROZEN_OFFICIAL_SOURCE_CHANGED')
    for relative, digest in pin['files'].items():
        path = (root / relative).resolve(strict=True)
        require(path.is_relative_to(root.resolve()) and common.sha(path) == digest,
                'STACKCANS_SOURCE_FILE_CHANGED:' + relative)
    span = candidate['subtask_boundary']; iv = candidate['candidate_intervention']
    require(span['stage'] == 'pick' and 'in the open cabinet' in span['language']
            and iv.get('joint') == candidate['object_identity'].get('access_joint')
            and iv.get('semantic') == 'closing_toward_zero'
            and abs(iv['target_angle_rad'] - iv['start_angle_rad'] * .5) < 1e-9,
            'STACKCANS_ACCESS_PREDICATE')
    require(span['start'] <= event - 8 < event + 9 <= span['end_exclusive'],
            'STACKCANS_SINGLE_SUBTASK_17_FRAME_WINDOW')
    geom = candidate['geometry_evidence']
    require(geom['all_can_bbox_min_gap_m'] >= .025 and geom['eef_point_minus_50mm_min_gap_m'] >= .025,
            'STACKCANS_EXISTING_SWEEP_SAFETY')
    with np.load(root / f'extras/episode_{episode:06d}/states.npz', allow_pickle=False) as packed:
        states = packed['states']
    actions = np.stack(pq.read_table(root / pin['parquet'], columns=['action'], use_threads=False)
                       .to_pandas()['action'].to_numpy())
    require(len(states) == len(actions) == candidate['estimated_rollout_length']
            and hashlib.sha256(states[event].tobytes()).hexdigest() ==
            candidate['candidate_event']['source_state_sha256'],
            'STACKCANS_OFFICIAL_ACTION_OR_EVENT_STATE_CHANGED')
    sys.path[:0] = [str(common.SERVICE / p) for p in
                    ('code_progressive_2400_v1_1', 'code_pretrain24_production_v14', 'code', 'code_v2',
                     'code_gpu_v1', 'code_recovery_refill_v1_3')]
    from history import History
    from refill import fingerprint as resident_fingerprint, historical_rejections, prior_rejection
    history = History(); history.update(common.read(common.SERVICE / 'production_index.json')['samples'])
    rejection = history.reject(candidate) or prior_rejection(candidate, historical_rejections())
    require(not rejection, str(rejection))
    require(output.is_relative_to(CODE.parent / 'cases'), 'STACKCANS_ISOLATION_PATH')
    template = common.SERVICE / 'code_v2/screen/D4/code'
    policy = common.read(template / 'STATIC_POLICY.json')
    require(policy['registry_sha256'] == common.sha(common.REGISTRY), 'STACKCANS_STATIC_REGISTRY_PIN')
    material = {}
    for name_, digest in policy['code_sha256'].items():
        path = template / name_
        require(path.resolve().is_relative_to(template.resolve()) and common.sha(path) == digest,
                'STACKCANS_ORIGINAL_STATIC_CODE_CHANGED:' + name_)
        material[name_] = path.read_bytes()
        if name_ == 'static_worker.py':
            material[name_] = patch_static_worker(material[name_].decode()).encode()
    output.mkdir(parents=True, exist_ok=False)
    for name_, raw in material.items():
        with (output / name_).open('xb') as stream:
            stream.write(raw)
    cpath = output / f'D4_ep{episode}.json'; emit(cpath, candidate)
    role = dict(family='D4', task='StackCans', joint=iv['joint'], side=iv['side'], phase='pick',
                geometry='Original directed-close sweep and mesh gates remain required')
    emit(output / 'TASK_ROLE_EVIDENCE.v1.json', dict(
        role=role, scope_authority='Q9 D4 TRAIN StackCans + verified FK labeler spans',
        original_scan=str(scan_path), original_scan_sha256=common.sha(scan_path),
        static='NOT_RUN', prefix='NOT_RUN', full='NOT_RUN'))
    policy.update(queue=[], candidate_sha256={cpath.name: common.sha(cpath)},
                  code_sha256={name_: common.sha(output / name_) for name_ in material})
    emit(output / 'STATIC_POLICY.json', policy)
    spec = dict(schema='rpcl-train-feasibility-stage-request/1', purpose='TRAIN_FEASIBILITY',
                family='D4', task='StackCans', episode=episode, event=event, boundary_wait_s=75,
                file_sha256={p.name: common.sha(p) for p in output.iterdir() if p.is_file()},
                source_draft_sha256=candidate['source_hash'], source_role=role,
                proposal_fingerprint=fingerprint,
                resident_proposal_fingerprint=resident_fingerprint(candidate),
                quota_sha256=common.sha(common.SERVICE / 'quota.json'),
                phases=[dict(phase='static', script='static_worker.py',
                             args=['--candidate', str(cpath), '--policy', str(output / 'STATIC_POLICY.json'),
                                   '--output', str(output / 'static')],
                             receipt='static/result.json', pass_status='PASS_STATIC_ONLY', wall_s=180)])
    path = output / 'STATIC_PROBE_SPEC.json'; emit(path, spec)
    return dict(status='ISOLATED_STACKCANS_STATIC_PREPARED', path=str(path), sha256=common.sha(path),
                episode=episode, event=event, parent=candidate['parent_source_id'], role=role)
