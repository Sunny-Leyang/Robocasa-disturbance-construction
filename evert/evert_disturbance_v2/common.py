from pathlib import Path
import hashlib
import json
import os
import sys
import time

SCHEMA = 'evert_disturbance_hybrid_v1'
DEFAULT_ROOT = Path('/data/rpcl/evert_disturbance_20261203/v2')
CAMERAS = {'agent': 'robot0_agentview_right', 'wrist': 'robot0_eye_in_hand'}


def configure_runtime_imports(defaults=()):
    """Use the release's external Python roots in the same order for each stage."""
    configured = os.environ.get('EVERT_RUNTIME_PATH')
    paths = [p for p in configured.split(os.pathsep) if p] if configured else list(defaults)
    sys.path[:] = paths + [p for p in sys.path if p not in paths]


def registry_path():
    return os.environ.get('RPCL_V2_REGISTRY', '/workspace/robocasa/robocasa/utils/dataset_registry.py')


def read(path):
    return json.loads(Path(path).read_text())


def sha(path):
    # Shared storage can report identical stat timestamps for rapid writes.
    # Always hash real content; higher-level PTS/geometry caches use this digest.
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    with temp.open('w') as f:
        json.dump(value, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def utc():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def append(path, value):
    import fcntl
    with Path(path).open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        f.write(json.dumps(dict({'at_utc':utc()}, **value),ensure_ascii=False,allow_nan=False)+'\n')
        f.flush()


def prepare(root=DEFAULT_ROOT):
    """Use pinned historical recipes as proposals; every trajectory is newly simulated."""
    import h5py
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    owners_path = Path('/data/rpcl/rpcl_q9_connection_recovery_20261122_v1/runtime/Q9_OWNERS.v1.json')
    owners = read(owners_path)['rows']
    owner_map = {r['task']: r for r in owners}
    assert len(owner_map) == 24
    for family in ('D1', 'D2', 'D3', 'D4'):
        group = [r for r in owners if r['family'] == family]
        assert len(group) == 6 and sum(r['split'] == 'TRAIN' for r in group) == 5
    index = read('/data/rpcl/newest_disturbance_data/resident_v1/production_index.json')
    jobs, excluded = {}, []
    for row in index['samples']:
        owner = owner_map.get(row['source_task'])
        if not owner or owner['family'] != row['family']:
            excluded.append(dict(execution_id=row['execution_id'], reason='TASK_FAMILY_NOT_IN_CURRENT_Q9'))
            continue
        with h5py.File(row['full_path']) as f:
            meta = json.loads(f['metadata_json'][()])
        provenance = meta['generation_protocol_v2']['provenance']
        event = meta['event']
        mutation = dict(object_name=event.get('object_name'), joint_name=event.get('joint_name'),
                        post_qpos=event['post_qpos'])
        # For free objects, choose the current pose plus the recorded displacement;
        # never force a stale full qpos into a newly warmed simulation.
        if event.get('object_name'):
            mutation['delta_xyz'] = event['position_delta']
            mutation['joint_name'] = None
        job = dict(family=row['family'], task=row['source_task'], split=owner['split'],
                   episode=row['source_episode'], event=row['event'], source_pin=provenance,
                   mutation=mutation, native_contact=meta['generation_protocol_v2'].get('native_contact'),
                   recipe_provenance=dict(path=row['full_path'], sha256=row['full_sha256']),
                   recipe_only=True)
        job['parent'] = fingerprint(dict(task=job['task'], episode=job['episode'],
                                        source=str(Path(provenance['root']).resolve())))
        job['id'] = fingerprint(job)
        jobs[job['id']] = job
    # Also include the repaired D4 physical case; prior Full output is not required.
    case = Path('/data/rpcl/rpcl_task_admission_20261117_v1/cases/firsttask_washing_ep21_e1897_muse_a19e8e45/D4_ep21.json')
    candidate = read(case)
    job = dict(family='D4', task='ReturnWashingSupplies', split='TRAIN', episode=21, event=1897,
               source_pin=candidate['source_pin_draft'],
               mutation=dict(object_name=None, joint_name=candidate['object_identity']['access_joint'],
                             post_qpos=[candidate['candidate_intervention']['target_angle_rad']]),
               native_contact=None, recipe_only=True,
               recipe_provenance=dict(path=str(case), sha256=sha(case)))
    job['parent'] = fingerprint(dict(task=job['task'], episode=21, source=job['source_pin']['root']))
    job['id'] = fingerprint(job)
    jobs[job['id']] = job
    queue = sorted(jobs.values(), key=lambda j: (j['family'], j['task'], j['episode'], j['event']))
    atomic(root / 'TASK_SPLIT.json', dict(owners=owners, provenance=dict(path=str(owners_path), sha256=sha(owners_path))))
    atomic(root / 'QUEUE.json', dict(schema=SCHEMA, prepared_utc=utc(), jobs=queue, excluded=excluded))
    config = dict(schema=SCHEMA, gpu=3, workers=1, target_per_family=600, target_per_task=100,
                  warmup_transitions=16, nominal_check_transitions=16,
                  native_state_l2_max=.09, max_body_position_error_m=.01,
                  max_eef_position_error_m=.01, onset_probe_transitions=16,
                  positive_transitions=4, visible_min_pixels=32, visible_min_delta_rgb=12,
                  visible_min_fraction=.001, reserve_gib=100, max_variants_per_parent=1,
                  compression='lzf', full_official_horizon=True, primary_views=['agent', 'wrist'])
    if not (root / 'CONFIG.json').exists():
        atomic(root / 'CONFIG.json', config)
    covered = {j['task'] for j in queue}
    report = dict(proposals=len(queue), by_family={f: sum(j['family'] == f for j in queue) for f in ('D1','D2','D3','D4')},
                  covered_tasks=len(covered), missing_tasks=[r for r in owners if r['task'] not in covered],
                  old_data_untouched=True, proposals_are_not_accepted_samples=True)
    atomic(root / 'PREPARATION.json', report)
    return report


def recipe_key(job):
    """Ignore version/round metadata, distinguish genuinely changed interventions."""
    mutation=job['mutation']
    return fingerprint(dict(source=str(Path(job['source_pin']['root']).resolve()),
        task=job['task'],episode=job['episode'],event=job['event'],
        object=mutation.get('object_name'),joint=mutation.get('joint_name'),
        delta=[round(float(x),8) for x in mutation.get('delta_xyz',[])],
        post=[round(float(x),8) for x in ([] if mutation.get('object_name') else mutation.get('post_qpos',[]))]))


def register_jobs(root,jobs):
    """Merge under one lock: concurrent families cannot lose each other's jobs."""
    import fcntl
    root=Path(root)
    with (root/'queue.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        queue=read(root/'QUEUE.json');known={job['id'] for job in queue['jobs']}
        queue['jobs'].extend(job for job in jobs if job['id'] not in known)
        atomic(root/'QUEUE.json',queue)
        return queue
