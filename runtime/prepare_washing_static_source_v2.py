"""Freeze a ReturnWashingSupplies D4 Static request from successor discovery.

Door-intervention candidate: all frozen-source, annotation, window,
action/state, history, and sweep-gap checks run before emission; the
D4 Static template is emitted verbatim. No gate is weakened.
"""
import argparse, hashlib, json, sys
from pathlib import Path

CODE = Path('/data/rpcl/rpcl_task_admission_20261117_v1/code')
sys.path.insert(0, str(CODE))
import admission_discovery as common
import admission_discovery_washing_v1 as washing


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def emit(path, content):
    with path.open('x') as stream:
        json.dump(content, stream, indent=2, allow_nan=False)
        stream.write('\n')


def verify_role(candidate, annotation, objects):
    span = candidate['subtask_boundary']
    ident = candidate['object_identity']
    mutation = candidate['candidate_intervention']
    require((candidate['disturbance_type'], candidate['task_name'], candidate['admission_role']) ==
            ('D4', 'ReturnWashingSupplies', 'WASH_D4'), 'WASHING_ROLE_SCOPE')
    require(span in annotation['eligible_spans'] and span['stage'] == 'place'
            and span['name'] == 'PickPlaceSinkToCabinet'
            and common.normalize(span['language']).startswith('place ')
            and common.normalize(span['language']).endswith('in the cabinet'),
            'WASHING_OFFICIAL_PLACE_ROLE')
    require(mutation.get('joint') == ident.get('access_joint')
            and mutation.get('semantic') == 'closing_toward_zero'
            and abs(mutation['target_angle_rad'] - mutation['start_angle_rad'] * .5) < 1e-9,
            'WASHING_DOOR_INTERVENTION')
    require(set(ident['objects_to_check']) <= set(objects), 'WASHING_CARRIED_OBJECTS')
    event = candidate['candidate_event']['frame']
    require(span['start'] <= event - 8 < event + 9 <= span['end_exclusive'],
            'WASHING_SINGLE_SUBTASK_17_FRAME_WINDOW')
    geom = candidate['geometry_evidence']
    require(geom['all_bowl_bbox_min_gap_m'] >= .025 and geom['eef_point_minus_50mm_min_gap_m'] >= .025,
            'WASHING_EXISTING_SWEEP_SAFETY')
    return dict(family='D4', task='ReturnWashingSupplies', joint=mutation['joint'],
                side=mutation['side'], phase='place',
                geometry='Original directed-close sweep and mesh gates remain required')


def prepare(scan_path, fingerprint, output):
    import numpy as np
    import pyarrow.parquet as pq

    scan = common.read(scan_path)
    candidate, = [row for row in scan['candidates'] if row['proposal_fingerprint'] == fingerprint]
    ctx = washing.source_context('D4', 'ReturnWashingSupplies')
    common.candidate_fingerprint = washing.candidate_fingerprint
    require(candidate['validation_status'] == common.CANDIDATE_STATUS
            and washing.candidate_fingerprint(candidate) == fingerprint,
            'WASHING_CANDIDATE_FINGERPRINT_CHANGED')
    pin = candidate['source_pin_draft']
    episode, event = candidate['source_episode'], candidate['candidate_event']['frame']
    official, = [row for row in ctx['inventory'] if row['episode_index'] == episode]
    require((pin['task'], pin['domain'], pin['kind'], pin['episode_index']) ==
            ('ReturnWashingSupplies', 'pretrain', 'composite', episode)
            and pin['root'] == str(ctx['root']) and pin['official_registry_path'] == ctx['relative']
            and candidate['parent_source_id'] == ctx['parent'](episode)
            and pin['episode_metadata'] == official
            and pin['task_definition_path'] == str(ctx['definition'])
            and pin['task_definition_sha256'] == ctx['pins']['task_definition_sha256'],
            'WASHING_FROZEN_OFFICIAL_SOURCE_CHANGED')
    for relative, digest in pin['files'].items():
        path = (ctx['root'] / relative).resolve(strict=True)
        require(path.is_relative_to(ctx['root'].resolve()) and common.sha(path) == digest,
                'WASHING_SOURCE_FILE_CHANGED:' + relative)
    require(common.digest(pin['files']) == candidate['source_hash'], 'WASHING_SOURCE_SHA_MAP_CHANGED')
    annotation = common.annotation(ctx, official)
    require(annotation['sha256'] == candidate['official_annotation_sha256']
            and annotation['parquet'] == pin['parquet'], 'WASHING_OFFICIAL_ANNOTATION_CHANGED')
    metadata = common.read(ctx['root'] / f'extras/episode_{episode:06d}/ep_meta.json')
    objects = {obj['name']: obj for obj in metadata['object_cfgs']}
    require(len(objects) == len(metadata['object_cfgs']), 'WASHING_AMBIGUOUS_OBJECT_ROLE')
    role = verify_role(candidate, annotation, objects)
    from d4_source_joint_binding_v2 import verify_source_joint
    model_rel=f'extras/episode_{episode:06d}/model.xml.gz'
    role['source_joint_binding']=verify_source_joint(ctx['root']/model_rel,pin['files'][model_rel],role['joint'],role['side'])
    with np.load(ctx['root'] / f'extras/episode_{episode:06d}/states.npz', allow_pickle=False) as packed:
        states = packed['states']
    action_table = pq.read_table(ctx['root'] / pin['parquet'], columns=['action'], use_threads=False).to_pandas()
    actions = np.stack(action_table['action'].to_numpy())
    require(len(states) == len(actions) == candidate['estimated_rollout_length']
            and hashlib.sha256(actions.tobytes()).hexdigest() == candidate['actions_array_sha256']
            and hashlib.sha256(states[event].tobytes()).hexdigest() == candidate['candidate_event']['source_state_sha256'],
            'WASHING_OFFICIAL_ACTION_OR_EVENT_STATE_CHANGED')
    sys.path[:0] = [str(common.SERVICE / p) for p in
        ('code_progressive_2400_v1_1', 'code_pretrain24_production_v14', 'code', 'code_v2', 'code_gpu_v1', 'code_recovery_refill_v1_3')]
    from history import History
    from refill import fingerprint as resident_fingerprint, historical_rejections, prior_rejection
    history = History()
    history.update(common.read(common.SERVICE / 'production_index.json')['samples'])
    rejection = history.reject(candidate) or prior_rejection(candidate, historical_rejections())
    require(not rejection, str(rejection))
    require(output.is_relative_to(CODE.parent / 'cases'), 'WASHING_ISOLATION_PATH')
    template = common.SERVICE / 'code_v2/screen/D4/code'
    policy = common.read(template / 'STATIC_POLICY.json')
    require(policy['registry_sha256'] == ctx['pins']['registry_sha256'], 'WASHING_STATIC_REGISTRY_PIN')
    material = {}
    for name_, digest in policy['code_sha256'].items():
        path = template / name_
        require(path.resolve().is_relative_to(template.resolve()) and common.sha(path) == digest,
                'WASHING_ORIGINAL_STATIC_CODE_CHANGED:' + name_)
        material[name_] = path.read_bytes()
        from d4_source_joint_binding_v2 import patch_directed_contract,patch_static_worker
        if name_=='directed_contract.py':
            material[name_]=patch_directed_contract(material[name_].decode()).encode()
        elif name_=='static_worker.py':
            material[name_]=patch_static_worker(material[name_].decode()).encode()
    material['d4_source_joint_binding_v2.py']=Path(__file__).with_name('d4_source_joint_binding_v2.py').read_bytes()
    output.mkdir(parents=True, exist_ok=False)
    for name_, raw in material.items():
        with (output / name_).open('xb') as stream:
            stream.write(raw)
    cpath = output / f'D4_ep{episode}.json'
    emit(cpath, candidate)
    emit(output / 'TASK_ROLE_EVIDENCE.v1.json', dict(role=role,
        scope_authority='Q9 D4 TRAIN + verified Pretrain24 Train scope (quota roster successor recorded)',
        current_source_pins=ctx['pins'], original_scan=str(scan_path),
        original_scan_sha256=common.sha(scan_path),
        static='NOT_RUN', prefix='NOT_RUN', full='NOT_RUN'))
    policy.update(queue=[], candidate_sha256={cpath.name: common.sha(cpath)},
                  code_sha256={name_: common.sha(output / name_) for name_ in material})
    emit(output / 'STATIC_POLICY.json', policy)
    spec = dict(schema='rpcl-train-feasibility-stage-request/1', purpose='TRAIN_FEASIBILITY',
        family='D4', task='ReturnWashingSupplies', episode=episode, event=event, boundary_wait_s=75,
        file_sha256={path.name: common.sha(path) for path in output.iterdir() if path.is_file()},
        source_draft_sha256=candidate['source_hash'], source_role=role, proposal_fingerprint=fingerprint,
        resident_proposal_fingerprint=resident_fingerprint(candidate), quota_sha256=ctx['pins']['quota_sha256'],
        phases=[dict(phase='static', script='static_worker.py',
            args=['--candidate', str(cpath), '--policy', str(output / 'STATIC_POLICY.json'),
                  '--output', str(output / 'static')],
            receipt='static/result.json', pass_status='PASS_STATIC_ONLY', wall_s=180)])
    path = output / 'STATIC_PROBE_SPEC.json'
    emit(path, spec)
    return dict(status='ISOLATED_WASHING_STATIC_PREPARED', path=str(path), sha256=common.sha(path),
                episode=episode, event=event, parent=candidate['parent_source_id'], role=role)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scan', type=Path)
    parser.add_argument('fingerprint')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.scan, args.fingerprint, args.output), indent=2))
