"""Bind the existing D1 physical checks to a unique bowl in RestockBowls."""
import ast
from pathlib import Path

TASK = 'RestockBowls'
TARGET = 'obj2'
ROLE_VERSION = 'restock-bowls-d1-counter-bowl/3'
PRIMITIVE = 'PickPlaceCounterToCabinet'


def replace_one(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'D1_RESTOCK_TEMPLATE_CHANGED: {old}')
    return source.replace(old, new, 1)


def verify_role(candidate, objects, stage, primitive, language):
    import re
    identity = candidate['object_identity']
    proposed = candidate['candidate_intervention']
    span = candidate['subtask_boundary']
    match = re.fullmatch('pick(?: up)? (?:a|the) bowl from the counter[.!]?', ' '.join(language.casefold().replace('_', ' ').split()))
    if (candidate['disturbance_type'], candidate['task_name']) != ('D1', 'RestockBowls') or (stage, primitive, language) != (span['stage'], span['name'], span['language']) or stage != 'pick' or (primitive != 'PickPlaceCounterToCabinet') or (not match) or (identity['name'] not in objects) or (objects[identity['name']]['info']['cat'].strip().casefold() != 'bowl') or (objects[identity['name']].get('graspable') is False) or ((identity['body'], identity['joint'], identity['category']) != (identity['name'] + '_main', identity['name'] + '_joint0', 'bowl')) or (proposed['object_name'] != identity['name']):
        raise ValueError('D1_RESTOCK_COUNTER_PICK_ROLE')
    return {'task': 'RestockBowls', 'target': identity['name'], 'category': 'bowl', 'phase': 'pick'}

def patch_runtime_role(base_d1_patch, code, final, mapping):
    if mapping['task'] != TASK or mapping['target'] != TARGET:
        raise ValueError('D1_RESTOCK_RUNTIME_ROLE')
    base_d1_patch(code, final, mapping)
    for path in (code/'run_prefix.py', code/'run_full.py', final/'independent_readback.py'):
        source = path.read_text().replace('FoodCleanup', TASK).replace('food0 displacement', 'obj2 displacement')
        if path.name == 'independent_readback.py':
            source = patch_independent(source)
        ast.parse(source)
        path.write_text(source)


def patch_independent(source):
    anchor = "    role=read(CODE/'task_role_mapping.json')"
    strict = anchor + """
    if (role['task']!='RestockBowls' or spec['source']['task']!='RestockBowls'
            or role['target']!='obj2' or spec['physical_contract']['mutation']['object_name']!='obj2'):
        raise ValueError('D1_RESTOCK_INDEPENDENT_TASK_OR_MUTATION_MISMATCH')"""
    if 'D1_INDEPENDENT_TASK_ROLE_BINDING' not in source:
        raise ValueError('D1_RESTOCK_INDEPENDENT_BASE_BINDING_MISSING')
    return replace_one(source, anchor, strict)


def current_q9():
    import hashlib,importlib.util
    path=Path('/data/rpcl/rpcl_q9_connection_recovery_20261122_v1/runtime/q9_guard_v1.py')
    if hashlib.sha256(path.read_bytes()).hexdigest()!='0cddfd27bcd6b3e5fe2272e5e32700cbecb910bd8f363254a6ffaa8c69395874':
        raise ValueError('RESTOCK_CURRENT_Q9_GUARD_CHANGED')
    spec=importlib.util.spec_from_file_location('restock_prefix_current_q9',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

def verify_current_scope(scope,sha):
    train=Path(scope['verification_train_path']);val=Path(scope['verification_val_path'])
    if (sha(train)!=scope['verification_train_sha256']or sha(val)!=scope['verification_val_sha256']
        or TASK not in train.read_text().splitlines()or TASK in val.read_text().splitlines()
        or TASK in scope['heldout_test_candidates']
        or scope['disturbance_assignment'].get(TASK)not in(None,'disturbance_pretrain_train')):
        raise ValueError('D1_RESTOCK_SPLIT')
    guard=current_q9()
    if guard.identity(dict(family='D1',task=TASK,split='TRAIN'))!=('D1',TASK,'TRAIN'):
        raise ValueError('D1_RESTOCK_CURRENT_Q9_OWNER')

def bind_evidence(item, candidate, result, scope_path, sha, read, static_pass, service):
    pin = candidate['source_pin_draft']
    ep = pin['episode_index']
    event = result['event']
    original = Path(item['candidate'])
    evidence = Path(item['evidence'])
    code = Path(pin['task_definition_path'])
    scope = read(scope_path)
    verify_current_scope(scope,sha)
    if (not static_pass(item, service/'attempts'/item['static_ancestor'])
        or sha(original) != item['candidate_sha256']
        or sha(evidence/'result.json') != item['result_sha256']
        or (pin['task'], pin['domain'], pin['kind']) != (TASK, 'pretrain', 'composite')
        or pin != result['source_pin_draft'] or candidate['parent_source_id'] != result['parent_source_id']
        or sha(code) != pin['task_definition_sha256']):
        raise ValueError('D1_RESTOCK_SOURCE_STATIC_BINDING')
    relative = f'extras/episode_{ep:06d}/ep_meta.json'
    metadata = Path(pin['root'])/relative
    if sha(metadata) != pin['files'][relative]:
        raise ValueError('D1_RESTOCK_METADATA_HASH')
    rows = read(metadata)['object_cfgs']
    objects = {row['name']: row for row in rows}
    if len(objects) != len(rows):
        raise ValueError('D1_RESTOCK_DUPLICATE_METADATA_NAME')
    span = candidate['subtask_boundary']
    role = verify_role(candidate, objects, span['stage'], span['name'], span['language'])
    if candidate['object_identity']['name']!=TARGET:raise ValueError('RESTOCK_PREFIX_ONLY_VERIFIED_OBJ2_ROLE')
    plan = result['plan']
    if ((plan['subtask_start'], plan['subtask_end_exclusive']) != (span['start'], span['end_exclusive'])
        or plan['official_stage'] != 'pick' or plan['event_transition'] != event
        or (plan['frame_start'], plan['frame_end_exclusive']) != (event-8, event+9)
        or not span['start'] <= event-8 < event+9 <= span['end_exclusive']
        or result.get('task_role_binding') != role):
        raise ValueError('D1_RESTOCK_STATIC_PICK_EVIDENCE')
    certificate = evidence/'source_native_contact_certificate.json'
    cert = read(certificate)
    if (sha(certificate) != read(evidence/'SHA256.json')[certificate.name]
        or cert['target_object'] != TARGET or cert['intervention_frame'] != event
        or cert['first_native_contact_frame']-cert['margin_frames'] != event
        or not span['start'] <= cert['first_native_contact_frame'] < span['end_exclusive']
        or cert['source_event_state_sha256'] != result['source_event_state_sha256']):
        raise ValueError('D1_RESTOCK_NATIVE_CERTIFICATE')
    return dict(scope_authority='PINNED_CURRENT_Q9_AND_FROZEN_PRETRAIN24_SPLIT',legacy_roster_assignment=scope['disturbance_assignment'].get(TASK),version=ROLE_VERSION, family='D1', task=TASK, episode=ep, event=event,
                parent=candidate['parent_source_id'], source_root=pin['root'],
                candidate_sha256=sha(original), static_sha256=sha(evidence/'result.json'),
                task_definition_sha256=sha(code), scope_sha256=sha(scope_path), scope_path=str(scope_path),
                split='disturbance_pretrain_train', phase='pick', target=TARGET, object_bodies=['obj2_main'],
                native_certificate_sha256=sha(certificate), support_geom=result['support_geom'])
