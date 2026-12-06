"""Freeze a RestockBowls D1 Static request from successor discovery.

Mirrors prepare_alcohol_static_taskfirst_v1: every frozen-source,
annotation, window, action/state, history, and geometry check runs
before emission; the D1 Static worker is patched only by retargeting
its native-contact object from 'obj' to the candidate's picked bowl,
with an injected verify_role (dishwasher patch pattern). No gate is
weakened; failures raise and no package is emitted.
"""
import argparse, hashlib, json, sys
from pathlib import Path

CODE = Path('/data/rpcl/rpcl_task_admission_20261117_v1/code')
sys.path.insert(0, str(CODE))
import admission_discovery as common
import admission_discovery_restock_v1 as restock


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def emit(path, content):
    with path.open('x') as stream:
        json.dump(content, stream, indent=2, allow_nan=False)
        stream.write('\n')


def verify_role(candidate, ctx, annotation, objects):
    span = candidate['subtask_boundary']
    ident = candidate['object_identity']
    mutation = candidate['candidate_intervention']
    require((candidate['disturbance_type'], candidate['task_name'], candidate['admission_role']) ==
            ('D1', 'RestockBowls', 'RESTOCK_D1'), 'RESTOCK_ROLE_SCOPE')
    require(span in annotation['eligible_spans'] and span['stage'] == 'pick'
            and span['name'] == 'PickPlaceCounterToCabinet'
            and common.normalize(span['language']) in
                ('pick up a bowl from the counter', 'pick up the bowl from the counter'),
            'RESTOCK_OFFICIAL_PICK_ROLE')
    require(ident['name'] == mutation['object_name']
            and ident['body'] == ident['name'] + '_main'
            and ident['joint'] == ident['name'] + '_joint0'
            and objects[ident['name']]['info']['cat'] == 'bowl'
            and objects[ident['name']].get('graspable') is not False,
            'RESTOCK_SOURCE_OBJECT_IDENTITY')
    event = candidate['candidate_event']['frame']
    require(span['start'] <= event - 8 < event + 9 <= span['end_exclusive'],
            'RESTOCK_SINGLE_SUBTASK_17_FRAME_WINDOW')
    require(mutation['coarse_geometry']['projection_covers_with_25mm_margin'] is True
            and mutation['other_object_outer_aabb_gap_m'] >= .025
            and mutation['eef_point_minus_50mm_proxy_gap_m'] >= .025,
            'RESTOCK_EXISTING_LEVEL1_COARSE_SAFETY')
    return dict(family='D1', task='RestockBowls', target=ident['name'],
                category='bowl', phase='pick',
                geometry='Original Level1 mesh and visibility remain required')


def patch_worker(raw, candidate):
    import inspect
    name = candidate['object_identity']['name']

    def verify_role_worker(candidate, objects, stage, primitive, language):
        import re
        identity = candidate['object_identity']
        proposed = candidate['candidate_intervention']
        span = candidate['subtask_boundary']
        match = re.fullmatch(r'pick(?: up)? (?:a|the) bowl from the counter[.!]?',
                             ' '.join(language.casefold().replace('_', ' ').split()))
        if (
            (candidate['disturbance_type'], candidate['task_name']) != ('D1', 'RestockBowls')
            or (stage, primitive, language) != (span['stage'], span['name'], span['language'])
            or stage != 'pick' or primitive != 'PickPlaceCounterToCabinet'
            or not match
            or identity['name'] not in objects
            or objects[identity['name']]['info']['cat'].strip().casefold() != 'bowl'
            or objects[identity['name']].get('graspable') is False
            or (identity['body'], identity['joint'], identity['category'])
            != (identity['name'] + '_main', identity['name'] + '_joint0', 'bowl')
            or proposed['object_name'] != identity['name']
        ):
            raise ValueError('D1_RESTOCK_COUNTER_PICK_ROLE')
        return {'task': 'RestockBowls', 'target': identity['name'],
                'category': 'bowl', 'phase': 'pick'}

    def replace_one(source, old, new):
        if source.count(old) != 1:
            raise ValueError('RESTOCK_STATIC_TEMPLATE_DRIFT:' + old[:60])
        return source.replace(old, new, 1)

    import textwrap
    raw = replace_one(raw, 'CODE=Path(', textwrap.dedent(inspect.getsource(verify_role_worker)) + '\nCODE=Path(')
    raw = replace_one(raw, "   resolve_target(pin['task'],meta)\n", """   objects={o['name']:o for o in meta['object_cfgs']}
   if len(objects)!=len(meta['object_cfgs']) or pin['task']!='RestockBowls':
    raise ValueError('D1_RESTOCK_METADATA_IDENTITY')
   vocabulary={r['task_index']:r['task'] for r in map(json.loads,(root/'meta/tasks.jsonl').read_text().splitlines())}
   def source_text(frame):
    raw=df['annotation.human.subtask'].iloc[frame]
    return raw if isinstance(raw,str) and raw in vocabulary.values() else vocabulary[int(raw)]
   def source_role(frame):
    return verify_role_worker(candidate,objects,stages[frame],names[frame],source_text(frame))
   result['task_role_binding']=source_role(event)
""")
    raw = replace_one(raw, "body_name2id('obj_main')", "body_name2id('%s_main')" % name)
    raw = replace_one(raw, "obj_body_id={'obj':target_body}", "obj_body_id={'%s':target_body}" % name)
    raw = replace_one(raw, "geom_sets(fake,'obj')", "geom_sets(fake,'%s')" % name)
    raw = replace_one(raw, "'target_object':'obj'", "'target_object':'%s'" % name)
    raw = replace_one(raw, "original_candidate_event_preserved=True",
                      "original_candidate_event_preserved=(event==candidate['candidate_event']['frame'])")
    from restock_frozen_precontact_v2 import patch_worker as bind_frozen_event
    raw=bind_frozen_event(raw)
    compile(raw, 'restock_static_worker.py', 'exec')
    return raw


def prepare(scan_path, fingerprint, output):
    import numpy as np
    import pyarrow.parquet as pq

    scan = common.read(scan_path)
    candidate, = [row for row in scan['candidates'] if row['proposal_fingerprint'] == fingerprint]
    ctx = restock.source_context('D1', 'RestockBowls')
    require(candidate['validation_status'] == common.CANDIDATE_STATUS
            and common.candidate_fingerprint(candidate) == fingerprint,
            'RESTOCK_CANDIDATE_FINGERPRINT_CHANGED')
    pin = candidate['source_pin_draft']
    episode, event = candidate['source_episode'], candidate['candidate_event']['frame']
    official, = [row for row in ctx['inventory'] if row['episode_index'] == episode]
    require((pin['task'], pin['domain'], pin['kind'], pin['episode_index']) ==
            ('RestockBowls', 'pretrain', 'composite', episode)
            and pin['root'] == str(ctx['root']) and pin['official_registry_path'] == ctx['relative']
            and candidate['parent_source_id'] == ctx['parent'](episode)
            and pin['episode_metadata'] == official
            and pin['task_definition_path'] == str(ctx['definition'])
            and pin['task_definition_sha256'] == ctx['pins']['task_definition_sha256'],
            'RESTOCK_FROZEN_OFFICIAL_SOURCE_CHANGED')
    for relative, digest in pin['files'].items():
        path = (ctx['root'] / relative).resolve(strict=True)
        require(path.is_relative_to(ctx['root'].resolve()) and common.sha(path) == digest,
                'RESTOCK_SOURCE_FILE_CHANGED:' + relative)
    require(common.digest(pin['files']) == candidate['source_hash'], 'RESTOCK_SOURCE_SHA_MAP_CHANGED')
    annotation = common.annotation(ctx, official)
    require(annotation['sha256'] == candidate['official_annotation_sha256']
            and annotation['parquet'] == pin['parquet'], 'RESTOCK_OFFICIAL_ANNOTATION_CHANGED')
    metadata = common.read(ctx['root'] / f'extras/episode_{episode:06d}/ep_meta.json')
    objects = {obj['name']: obj for obj in metadata['object_cfgs']}
    require(len(objects) == len(metadata['object_cfgs']), 'RESTOCK_AMBIGUOUS_OBJECT_ROLE')
    role = verify_role(candidate, ctx, annotation, objects)
    with np.load(ctx['root'] / f'extras/episode_{episode:06d}/states.npz', allow_pickle=False) as packed:
        states = packed['states']
    action_table = pq.read_table(ctx['root'] / pin['parquet'], columns=['action'], use_threads=False).to_pandas()
    actions = np.stack(action_table['action'].to_numpy())
    require(len(states) == len(actions) == candidate['estimated_rollout_length']
            and hashlib.sha256(actions.tobytes()).hexdigest() == candidate['actions_array_sha256']
            and hashlib.sha256(states[event].tobytes()).hexdigest() == candidate['candidate_event']['source_state_sha256'],
            'RESTOCK_OFFICIAL_ACTION_OR_EVENT_STATE_CHANGED')
    sys.path[:0] = [str(common.SERVICE / p) for p in
        ('code_progressive_2400_v1_1', 'code_pretrain24_production_v14', 'code', 'code_v2', 'code_gpu_v1', 'code_recovery_refill_v1_3')]
    from history import History
    from refill import fingerprint as resident_fingerprint, historical_rejections, prior_rejection
    history = History()
    history.update(common.read(common.SERVICE / 'production_index.json')['samples'])
    rejection = history.reject(candidate) or prior_rejection(candidate, historical_rejections())
    require(not rejection, str(rejection))
    require(output.is_relative_to(CODE.parent / 'cases'), 'RESTOCK_ISOLATION_PATH')
    template = common.SERVICE / 'code_v2/screen/D1/code'
    policy = common.read(template / 'STATIC_POLICY.json')
    require(policy['registry_sha256'] == ctx['pins']['registry_sha256'], 'RESTOCK_STATIC_REGISTRY_PIN')
    material = {}
    for name_, digest in policy['code_sha256'].items():
        path = template / name_
        require(path.resolve().is_relative_to(template.resolve()) and common.sha(path) == digest,
                'RESTOCK_ORIGINAL_STATIC_CODE_CHANGED:' + name_)
        material[name_] = (patch_worker(path.read_text(), candidate).encode()
                           if name_ == 'static_worker.py' else path.read_bytes())
    output.mkdir(parents=True, exist_ok=False)
    for name_, raw in material.items():
        with (output / name_).open('xb') as stream:
            stream.write(raw)
    cpath = output / f'D1_ep{episode}.json'
    emit(cpath, candidate)
    emit(output / 'TASK_ROLE_EVIDENCE.v1.json', dict(role=role,
        scope_authority='Q9 D1 TRAIN + verified Pretrain24 Train scope (quota roster successor recorded)',
        current_source_pins=ctx['pins'], original_scan=str(scan_path),
        original_scan_sha256=common.sha(scan_path),
        static='NOT_RUN', prefix='NOT_RUN', full='NOT_RUN'))
    policy.update(queue=[], candidate_sha256={cpath.name: common.sha(cpath)},
                  code_sha256={name_: common.sha(output / name_) for name_ in material})
    emit(output / 'STATIC_POLICY.json', policy)
    spec = dict(schema='rpcl-train-feasibility-stage-request/1', purpose='TRAIN_FEASIBILITY',
        family='D1', task='RestockBowls', episode=episode, event=event, boundary_wait_s=75,
        file_sha256={path.name: common.sha(path) for path in output.iterdir() if path.is_file()},
        source_draft_sha256=candidate['source_hash'], source_role=role, proposal_fingerprint=fingerprint,
        resident_proposal_fingerprint=resident_fingerprint(candidate), quota_sha256=ctx['pins']['quota_sha256'],
        phases=[dict(phase='static', script='static_worker.py',
            args=['--candidate', str(cpath), '--policy', str(output / 'STATIC_POLICY.json'),
                  '--output', str(output / 'static')],
            receipt='static/result.json', pass_status='PASS_STATIC_ONLY', wall_s=180)])
    path = output / 'STATIC_PROBE_SPEC.json'
    emit(path, spec)
    return dict(status='ISOLATED_RESTOCK_STATIC_PREPARED', path=str(path), sha256=common.sha(path),
                episode=episode, event=event, parent=candidate['parent_source_id'], role=role)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scan', type=Path)
    parser.add_argument('fingerprint')
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.scan, args.fingerprint, args.output), indent=2))
