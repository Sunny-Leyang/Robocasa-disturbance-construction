"""Fail-closed generation contracts. No simulator, replay, or training imports.

Frame spans are half-open; transition t consumes frames t and t+1.
The trusted source catalog must be independently reviewed before runtime use.
"""
from __future__ import annotations
import ast
import hashlib
import json
import os
from pathlib import Path

VERSION = 'rpcl-disturbance-generation-v2'
FAMILIES = {
    'manipulation_target_changed': ('D1', {'pick'}),
    'reference_or_receptacle_changed': ('D2', {'place'}),
    'path_or_workspace_obstruction': ('D3', {'place'}),
    'task_precondition_violated': ('D4', {'pick', 'place'}),
}


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def official_composite_registry(path):
    """Parse only literal registry data; never import RoboCasa or execute Python."""
    tree = ast.parse(Path(path).read_text())
    def literal(node):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {'dict', 'OrderedDict'}:
            if node.args or any(k.arg is None for k in node.keywords):
                raise ValueError('NONLITERAL_REGISTRY')
            return {k.arg: literal(k.value) for k in node.keywords}
        return ast.literal_eval(node)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'COMPOSITE_TASK_DATASETS' for t in node.targets):
            return literal(node.value)
    raise ValueError('OFFICIAL_COMPOSITE_REGISTRY_MISSING')


def verify_source(root, episode, catalog_path, registry_path):
    """Bind registry classification, metadata, identity and pinned source bytes."""
    root = Path(root).resolve()
    catalog = read_json(catalog_path)
    if catalog.get('status') != 'REVIEWED':
        raise ValueError('REVIEWED_SOURCE_CATALOG_REQUIRED')
    if catalog.get('registry_sha256') != sha256(registry_path):
        raise ValueError('REGISTRY_PIN_MISMATCH')
    rows = [r for r in catalog.get('episodes', []) if Path(r['root']).resolve() == root and r['episode_index'] == episode]
    if len(rows) != 1:
        raise ValueError('SOURCE_NOT_PINNED')
    row = rows[0]
    if (row.get('domain'), row.get('kind')) != ('pretrain', 'composite'):
        raise ValueError('OFFICIAL_PRETRAIN_COMPOSITE_REQUIRED')
    task = row['task']
    registry = official_composite_registry(registry_path)
    official = registry.get(task, {}).get('pretrain', {}).get('human_path')
    if not official or row.get('official_registry_path') != official:
        raise ValueError('TASK_NOT_OFFICIAL_PRETRAIN_COMPOSITE')
    required = {'extras/dataset_meta.json', 'meta/info.json', 'meta/tasks.jsonl', 'meta/episodes.jsonl',
                f'extras/episode_{episode:06d}/ep_meta.json', f'extras/episode_{episode:06d}/states.npz',
                f'extras/episode_{episode:06d}/model.xml.gz', row['parquet']}
    if not required <= row.get('files', {}).keys():
        raise ValueError('INCOMPLETE_SOURCE_PINS')
    for relative, digest in row['files'].items():
        path = (root / relative).resolve()
        if not path.is_relative_to(root) or not path.is_file() or sha256(path) != digest:
            raise ValueError('SOURCE_FILE_HASH_MISMATCH:' + relative)
    meta = read_json(root / 'extras/dataset_meta.json')
    env = meta['env_args']
    if meta.get('env') != task or env['env_name'] != task:
        raise ValueError('TASK_METADATA_MISMATCH')
    # Asset split is corroboration, not proof of the official dataset domain.
    if env['env_kwargs'].get('obj_instance_split') != 'pretrain':
        raise ValueError('OBJECT_SPLIT_MISMATCH')
    episodes = [json.loads(x) for x in (root / 'meta/episodes.jsonl').read_text().splitlines() if x.strip()]
    matches = [r for r in episodes if r.get('episode_index') == episode]
    if len(matches) != 1 or matches[0] != row['episode_metadata']:
        raise ValueError('EPISODE_IDENTITY_MISMATCH')
    definition = Path(row['task_definition_path'])
    if sha256(definition) != row['task_definition_sha256']:
        raise ValueError('TASK_DEFINITION_HASH_MISMATCH')
    definition_tree = ast.parse(definition.read_text())
    if not any(isinstance(n, ast.ClassDef) and n.name == task for n in ast.walk(definition_tree)):
        raise ValueError('TASK_DEFINITION_CLASS_MISMATCH')
    return {**row, 'root': str(root), 'registry_path': str(registry_path),
            'registry_sha256': sha256(registry_path), 'catalog_sha256': sha256(catalog_path)}


def annotations(root, dataframe):
    vocab = {int(r['task_index']): r['task'] for r in
             (json.loads(x) for x in (Path(root) / 'meta/tasks.jsonl').read_text().splitlines() if x.strip())}
    def decode(value):
        # Official annotations use task vocabulary IDs; unresolved IDs fail closed.
        if isinstance(value, str) and value in vocab.values():
            return value
        return vocab[int(value)]
    stages = [decode(v) for v in dataframe['annotation.human.subtask_stage']]
    names = [decode(v) for v in dataframe['annotation.human.subtask_name']]
    subtasks = list(dataframe['subtask_idx'])
    return stages, names, subtasks


def subtask_span(stages, names, subtasks, event):
    n = len(stages)
    if len(names) != n or len(subtasks) != n or not 0 <= event < n - 1:
        raise ValueError('INVALID_OFFICIAL_ANNOTATIONS_OR_EVENT')
    if int(subtasks[event]) < 0 or not str(names[event]).strip():
        raise ValueError('UNRESOLVED_OFFICIAL_SUBTASK')
    # Stage and name changes also split a run, even if a coarse idx is constant.
    keys = list(zip(subtasks, names, stages))
    a, b = event, event + 1
    while a > 0 and keys[a - 1] == keys[event]: a -= 1
    while b < n and keys[b] == keys[event]: b += 1
    return a, b


def training_starts(labels, frame_start, frame_end, k=8, stride=16, protect=1):
    """Same transition-last indexing and positive protection as verification loader.

    No four-transition negative-duration interpretation is implemented.
    """
    if k < 1 or stride < 1 or protect < 0:
        raise ValueError('INVALID_SAMPLING_PARAMETERS')
    starts = set(range(frame_start, frame_end - k, stride))
    positives = [i for i in range(frame_start + k - 1, frame_end - 1) if labels[i] > .5]
    if protect:
        starts.update(i - k + 1 for i in positives[-protect:])
    return sorted(starts)


def plan_candidate(family, stages, names, subtasks, event, pre=8, post=8,
                   labels=None, k=8, stride=16, protect=1, native=None, state_hash=None):
    if family not in FAMILIES:
        raise ValueError('UNKNOWN_DISTURBANCE_FAMILY')
    a, b = subtask_span(stages, names, subtasks, event)
    code, allowed = FAMILIES[family]
    if stages[event] not in allowed:
        raise ValueError('FAMILY_STAGE_NOT_ALLOWED')
    if pre < k or post < 1:
        raise ValueError('INSUFFICIENT_REQUESTED_CONTEXT')
    # Fix boundaries before accepting the candidate. Never clamp or shift event.
    start, end = event - pre, event + post + 1
    if start < a or end > b:
        raise ValueError('INSUFFICIENT_CONTEXT_WITHIN_OFFICIAL_SUBTASK')
    if code == 'D1':
        if not native or native.get('status') != 'NATIVE_PRECONTACT_CERTIFIED':
            raise ValueError('NATIVE_CONTACT_EVIDENCE_REQUIRED')
        first, margin = native['first_native_contact_frame'], native['margin_frames']
        if (native['intervention_frame'] != event or margin < 1 or event != first - margin
                or first >= b or stages[first] != 'pick'
                or not state_hash or native['source_event_state_sha256'] != state_hash):
            raise ValueError('NATIVE_EVENT_MANIPULATION_MISMATCH')
    positives = []
    if labels is not None:
        if len(labels) != len(stages) - 1 or any(v not in (0, 1) for v in labels):
            raise ValueError('TRANSITION_LABEL_ALIGNMENT_MISMATCH')
        starts = training_starts(labels, start, end, k, stride, protect)
        positives = [s for s in starts if labels[s + k - 1] > .5]
    return {'version': VERSION, 'family': code, 'event_transition': event,
            'subtask_start': a, 'subtask_end_exclusive': b, 'official_stage': stages[event],
            'official_subtask_name': names[event], 'frame_start': start, 'frame_end_exclusive': end,
            'pre_transitions': pre, 'post_transitions': post, 'k': k, 'stride': stride,
            'positive_windows_per_segment': protect, 'positive_window_starts_source': positives}


def select_candidates(family, stages, names, subtasks, candidates, **kwargs):
    accepted, rejected = [], []
    for event in candidates:
        try: accepted.append(plan_candidate(family, stages, names, subtasks, event, **kwargs))
        except (ValueError, KeyError, IndexError) as exc: rejected.append({'event': event, 'reason': str(exc)})
    return accepted, rejected


def preflight(root, episode_index, episode, args):
    """Called before _make_env in both generation engines, for disturbance only."""
    registry = Path(os.environ.get('RPCL_V2_REGISTRY', '/workspace/robocasa/robocasa/utils/dataset_registry.py'))
    catalog = Path(os.environ.get('RPCL_V2_SOURCE_CATALOG', Path(__file__).with_name('rpcl_v2_sources.json')))
    provenance = verify_source(root, episode_index, catalog, registry)
    if Path(episode['parquet_path']).resolve() != (Path(root) / provenance['parquet']).resolve():
        raise ValueError('LOADED_PARQUET_IDENTITY_MISMATCH')
    dataframe = episode['dataframe']
    if any(int(v) != episode_index for v in dataframe['episode_index']):
        raise ValueError('PARQUET_EPISODE_INDEX_MISMATCH')
    if len(dataframe) != provenance['episode_metadata']['length'] or len(episode['states']) != len(dataframe):
        raise ValueError('SOURCE_FRAME_COUNT_MISMATCH')
    stages, names, subtasks = annotations(root, dataframe)
    event = int(args.intervention_frame)
    native = None
    if FAMILIES[args.disturbance_type][0] == 'D1':
        native_path = os.environ.get('RPCL_V2_NATIVE_CONTACT')
        if not native_path:
            raise ValueError('PREEXISTING_NATIVE_CONTACT_CERTIFICATE_REQUIRED')
        native = read_json(native_path)
        if native.get('source_episode_index') != episode_index or native.get('source_root') != str(Path(root).resolve()):
            raise ValueError('NATIVE_SOURCE_IDENTITY_MISMATCH')
        if native.get('source_parquet_sha256') != sha256(episode['parquet_path']):
            raise ValueError('NATIVE_SOURCE_HASH_MISMATCH')
        # Existing wrapper supplies a placeholder; use only the certified event,
        # before environment creation. Never search for a nearby valid timestamp.
        event = int(native['intervention_frame'])
        args.intervention_frame = event
    n = len(stages) - 1
    duration = int(args.label_duration)
    labels = [int(event <= i < (n if duration <= 0 else min(n, event + duration))) for i in range(n)]
    plan = plan_candidate(args.disturbance_type, stages, names, subtasks, event,
                          pre=int(os.environ.get('RPCL_V2_PRE', '8')),
                          post=int(os.environ.get('RPCL_V2_POST', '8')), labels=labels,
                          native=native, state_hash=hashlib.sha256(episode['states'][event].tobytes()).hexdigest())
    if read_json(Path(__file__).with_name('rpcl_v2_policy.json')).get('runtime_pilot') != 'AUTHORIZED':
        raise PermissionError('PRODUCTION_GATE_CLOSED')
    if args.overwrite:
        raise ValueError('V2_FULL_ROLLOUT_OVERWRITE_FORBIDDEN')
    return {'version': VERSION, 'provenance': provenance, 'plan': plan, 'native_contact': native,
            'injection_transition': event, 'observable_change_frame': None,
            'physical_presence': {'status': 'UNKNOWN_UNTIL_PHYSICAL_QA'},
            'training_labels': {'policy': 'preserved_generator_interval', 'requested_duration': duration,
                                'presence_equivalence': 'UNVERIFIED', 'negative_duration_4': 'BLOCKED_REFERENCE_DISCREPANCY'},
            'annotation_provenance': 'official nominal source, not disturbed reannotation',
            'full_rollout_required': True}


def require_retention(path, authorization=None):
    """No delete operation exists in v2. Explicit authorization requires manual audit."""
    raise PermissionError('FULL_DISTURBED_HDF5_REQUIRED_NO_AUTOMATIC_DELETE:' + str(path))


def offline_candidates(root, episode, family, bounds, duration):
    """Batch candidate pool from pinned official annotations, before any worker.

    D1 must enter through the native-contact handoff, never this random picker.
    """
    if family == 'manipulation_target_changed':
        raise ValueError('D1_REQUIRES_NATIVE_CONTACT_HANDOFF_NOT_RANDOM_SELECTION')
    import pandas as pd
    registry = Path(os.environ.get('RPCL_V2_REGISTRY', '/workspace/robocasa/robocasa/utils/dataset_registry.py'))
    catalog = Path(os.environ.get('RPCL_V2_SOURCE_CATALOG', Path(__file__).with_name('rpcl_v2_sources.json')))
    provenance = verify_source(root, episode, catalog, registry)
    dataframe = pd.read_parquet(Path(root) / provenance['parquet'], columns=[
        'annotation.human.subtask_stage','annotation.human.subtask_name','subtask_idx','episode_index'])
    if any(int(v) != episode for v in dataframe['episode_index']):
        raise ValueError('PARQUET_EPISODE_INDEX_MISMATCH')
    stages, names, subtasks = annotations(root, dataframe)
    # Determine each official run and stage before offering any injection index.
    valid = []
    for event in range(max(0, int(bounds[0])), min(len(stages)-2, int(bounds[1])) + 1):
        labels = [int(event <= i < min(len(stages)-1,event+duration)) for i in range(len(stages)-1)]
        try:
            valid.append(plan_candidate(family,stages,names,subtasks,event,
                pre=int(os.environ.get('RPCL_V2_PRE','8')),post=int(os.environ.get('RPCL_V2_POST','8')),labels=labels)['event_transition'])
        except ValueError:
            continue
    if not valid:
        raise ValueError('NO_STAGE_CONTAINED_CANDIDATE')
    return valid
