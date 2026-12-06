"""Durable orchestration for frozen RPCL jobs. Imports no simulator."""
from contextlib import closing, contextmanager
import fcntl
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import time
import uuid

from rpcl_generation_v2 import sha256

STAGES = ('rollout', 'telemetry', 'window', 'video', 'pending_archive')
REQUIRED = {
    'rollout': {'full', 'journal'},
    'telemetry': {'telemetry', 'pi'},
    'window': {'window', 'mapping'},
    'video': {'video'},
    'pending_archive': {'manifest'},
}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def fingerprint(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def validated_artifacts(paths, required, root):
    if set(paths) != required:
        raise ValueError('STAGE_ARTIFACT_SET')
    files = {}
    for key, name in paths.items():
        path = Path(name)
        if path.is_symlink() or not path.resolve().is_relative_to(root) or not path.is_file():
            raise ValueError('STAGE_ARTIFACT_PATH')
        if path.name.endswith(('.partial', '.tmp')) or path.stat().st_size == 0:
            raise ValueError('INCOMPLETE_ARTIFACT')
        with path.open('rb') as stream:
            import os
            os.fsync(stream.fileno())
        from rpcl_phase_b import sync_directory
        sync_directory(path.parent)
        files[key] = dict(path=str(path.resolve()), sha256=sha256(path), bytes=path.stat().st_size)
    return files


class Ledger:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / 'jobs.sqlite3'
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS jobs(
                    id TEXT PRIMARY KEY, spec TEXT NOT NULL,
                    output TEXT UNIQUE NOT NULL, execution_id TEXT UNIQUE NOT NULL
                );
                CREATE TABLE IF NOT EXISTS attempts(
                    id TEXT PRIMARY KEY, job TEXT NOT NULL REFERENCES jobs(id),
                    stage TEXT NOT NULL, status TEXT NOT NULL, directory TEXT NOT NULL,
                    started REAL NOT NULL, ended REAL, failure TEXT,
                    resources TEXT, artifacts TEXT
                );
                CREATE TABLE IF NOT EXISTS stages(
                    job TEXT NOT NULL REFERENCES jobs(id), stage TEXT NOT NULL,
                    attempt TEXT NOT NULL REFERENCES attempts(id), artifacts TEXT NOT NULL,
                    PRIMARY KEY(job,stage)
                );
                CREATE TABLE IF NOT EXISTS source_splits(
                    parent_source_id TEXT PRIMARY KEY, split TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS accepted(
                    job TEXT PRIMARY KEY REFERENCES jobs(id), execution_id TEXT UNIQUE NOT NULL,
                    rollout_id TEXT UNIQUE NOT NULL, full_sha256 TEXT UNIQUE NOT NULL,
                    receipt_sha256 TEXT NOT NULL, archive TEXT UNIQUE NOT NULL, result TEXT NOT NULL
                );
            """)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.db, timeout=30)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('PRAGMA synchronous=FULL')
            with db:
                yield db

    @contextmanager
    def job_lock(self, job):
        if len(job)!=64 or any(c not in '0123456789abcdef' for c in job):
            raise ValueError('INVALID_JOB_ID')
        with (self.root / f'{job}.lock').open('a') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            yield stream.fileno()

    def register(self, spec, *, admit):
        # Admission is trusted application code, never selected by the job JSON.
        admit(spec)
        payload = canonical(spec)
        job = fingerprint(spec)
        output = str(Path(spec['output']).resolve())
        if not Path(output).is_relative_to(self.root) or Path(output) == self.root:
            raise ValueError('OUTPUT_OUTSIDE_LEDGER')
        with self.connection() as db:
            db.execute('INSERT INTO jobs VALUES (?,?,?,?) ON CONFLICT(id) DO NOTHING',
                       (job, payload, output, spec['execution_id']))
        return job

    def get(self, job):
        with self.connection() as db:
            row = db.execute('SELECT spec FROM jobs WHERE id=?', (job,)).fetchone()
            if row is None:
                raise KeyError(job)
            return json.loads(row['spec'])

    def attempts(self, job):
        with self.connection() as db:
            return [dict(row) for row in db.execute(
                'SELECT * FROM attempts WHERE job=? ORDER BY started,id', (job,))]

    def completed(self, job):
        with self.connection() as db:
            rows = db.execute('SELECT stage,artifacts FROM stages WHERE job=?', (job,)).fetchall()
        return {r['stage']:json.loads(r['artifacts']) for r in rows}

    def checked_completed(self, job):
        completed = self.completed(job)
        for files in completed.values():
            for artifact in files.values():
                path = Path(artifact['path'])
                if path.is_symlink() or not path.is_file() or sha256(path) != artifact['sha256']:
                    raise ValueError('COMMITTED_STAGE_HASH_MISMATCH')
        return completed

    def commit(self, job, stage, attempt, files, resources):
        with self.connection() as db:
            db.execute('INSERT INTO stages VALUES (?,?,?,?)',
                       (job, stage, attempt, canonical(files)))
            db.execute('UPDATE attempts SET status=?,ended=?,artifacts=?,resources=? WHERE id=?',
                       ('completed', time.time(), canonical(files), canonical(resources), attempt))

    def advance(self, job, stage, *, admit, execute, recover, validate, max_attempts=2):
        """Advance one stage with trusted handlers and explicit evidence validation.

        recover returns a complete artifact mapping or None. A rollout handler
        always starts from the pinned initial state in its new attempt directory.
        """
        if stage not in STAGES or max_attempts < 1:
            raise ValueError('INVALID_STAGE_OR_ATTEMPT_LIMIT')
        with self.job_lock(job) as lease:
            spec = self.get(job)
            admit(spec)
            output = Path(spec['output']).resolve()
            if not output.is_relative_to(self.root) or output == self.root:
                raise ValueError('OUTPUT_OUTSIDE_LEDGER')
            done = self.checked_completed(job)
            if stage in done:
                return done[stage]
            if any(prior not in done for prior in STAGES[:STAGES.index(stage)]):
                raise ValueError('STAGE_PREREQUISITES')
            history = [r for r in self.attempts(job) if r['stage']==stage]
            for row in reversed(history):
                directory = Path(row['directory'])
                if row['status'] == 'running':
                    with self.connection() as db:
                        db.execute('UPDATE attempts SET status=?,ended=?,failure=? WHERE id=?',
                                   ('interrupted', time.time(), 'ORCHESTRATOR_INTERRUPTED', row['id']))
                paths = recover(spec, directory, done)
                if paths is not None:
                    files = validated_artifacts(paths, REQUIRED[stage], directory)
                    validate(spec, files, done)
                    self.commit(job, stage, row['id'], files, {'recovered':True})
                    return files
            if len(history) >= max_attempts:
                raise ValueError('ATTEMPT_BUDGET_EXHAUSTED')
            attempt = uuid.uuid4().hex
            directory = output / stage / attempt
            with self.connection() as db:
                db.execute('INSERT INTO attempts(id,job,stage,status,directory,started) VALUES(?,?,?,?,?,?)',
                           (attempt, job, stage, 'running', str(directory), time.time()))
            started = time.monotonic()
            try:
                directory.mkdir(parents=True, exist_ok=False)
                paths, resources = execute(spec, directory, done, lease)
                resources = dict(resources, wall_seconds=time.monotonic()-started)
                files = validated_artifacts(paths, REQUIRED[stage], directory)
                validate(spec, files, done)
                self.commit(job, stage, attempt, files, resources)
            except Exception as exc:
                with self.connection() as db:
                    db.execute('UPDATE attempts SET status=?,ended=?,failure=?,resources=? WHERE id=?',
                               ('failed', time.time(), f'{type(exc).__name__}: {exc}',
                                canonical({'wall_seconds':time.monotonic()-started}), attempt))
                raise
            return files

    def accept(self, job, source, archive, *, approved_receipt_sha256, validation, low_watermark_bytes):
        """Publish with the existing independent-QA gate and count atomically."""
        from rpcl_phase_b import inspect_bundle, publish_bundle
        with self.job_lock(job), self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            spec = self.get(job)
            archive = Path(archive)
            if archive.is_symlink():
                raise ValueError('ARCHIVE_DESTINATION_SYMLINK')
            archive = archive.resolve()
            if archive != Path(spec['approved_archive']).resolve() or not archive.is_relative_to(self.root):
                raise ValueError('ARCHIVE_DESTINATION_MISMATCH')
            done = self.checked_completed(job)
            if 'pending_archive' not in done:
                raise ValueError('PENDING_ARCHIVE_REQUIRED')
            args = dict(validation, approved_receipt_sha256=approved_receipt_sha256)
            source = Path(source)
            proof = inspect_bundle(archive if archive.exists() else source, **args)
            if (proof['execution_id'] != spec['execution_id'] or proof['family'] != spec['family']
                    or proof['event_transition'] != spec['event']
                    or proof['full_sha256'] != done['rollout']['full']['sha256']
                    or proof.get('pending_manifest_sha256') != done['pending_archive']['manifest']['sha256']
                    or proof['rollout_id'] != spec['rollout_id']
                    or proof['catalog_sha256'] != spec['source']['catalog_sha256']
                    or proof['artifact_sha256']['window.hdf5'] != done['window']['window']['sha256']
                    or proof['artifact_sha256']['telemetry.json'] != done['telemetry']['telemetry']['sha256']
                    or proof['artifact_sha256']['pi.json'] != done['telemetry']['pi']['sha256']):
                raise ValueError('APPROVED_JOB_BINDING')
            row = db.execute('SELECT * FROM accepted WHERE job=? OR execution_id=? OR rollout_id=? OR full_sha256=?',
                             (job, proof['execution_id'], proof['rollout_id'], proof['full_sha256'])).fetchall()
            if row and (len(row)!=1 or row[0]['job']!=job or row[0]['receipt_sha256']!=approved_receipt_sha256
                        or row[0]['archive']!=str(archive) or not archive.is_dir()):
                raise ValueError('DUPLICATE_OR_CONFLICTING_ACCEPTANCE')
            split = db.execute('SELECT split FROM source_splits WHERE parent_source_id=?',
                               (proof['parent_source_id'],)).fetchone()
            if split and split['split']!=proof['split']:
                raise ValueError('PARENT_SOURCE_SPLIT_LEAKAGE')
            result = publish_bundle(source, archive, low_watermark_bytes, qa_release=True, resume=True, **args)
            if result != proof:
                raise ValueError('APPROVED_REOPEN_CHANGED')
            if not row:
                db.execute('INSERT INTO source_splits VALUES (?,?) ON CONFLICT(parent_source_id) DO NOTHING',
                           (proof['parent_source_id'],proof['split']))
                db.execute('INSERT INTO accepted VALUES (?,?,?,?,?,?,?)',
                           (job, proof['execution_id'], proof['rollout_id'], proof['full_sha256'],
                            approved_receipt_sha256, str(archive), canonical(result)))
            return result

    def accepted_count(self):
        with self.connection() as db:
            return db.execute('SELECT count(*) FROM accepted').fetchone()[0]

def admit_frozen(spec, trusted_contracts):
    """Verify immutable source, event state, role evidence and worker version."""
    import numpy as np
    import pandas as pd
    from rpcl_generation_v2 import FAMILIES, annotations, plan_candidate, verify_source
    from rpcl_phase_b import validate_native
    from rpcl_runtime_evidence import validate_native_trace

    family = spec['family']
    kind, = (name for name, (code, _) in FAMILIES.items() if code == family)
    cfg, contract = spec['execution'], spec['physical_contract']
    if fingerprint(contract) not in trusted_contracts:
        raise ValueError('UNREVIEWED_PHYSICAL_CONTRACT')
    if (not spec['execution_id'] or not spec['rollout_id']
            or type(spec['seed']) is not int or not 0 <= spec['seed'] < 2**32
            or type(spec['event']) is not int
            or cfg['max_frames'] < 2 or not 0 < cfg['timeout_seconds'] <= 3600
            or cfg['reserved_bytes'] <= 0 or cfg['low_watermark_bytes'] <= 0
            or not 0 <= cfg['max_event_source_state_l2'] <= .09
            or cfg['renderer'] != 'egl' or cfg['camera'] != 'robot0_agentview_right' or cfg['fps'] != 20
            or sha256(cfg['worker']) != cfg['worker_sha256']
            or not cfg['runtime_files']
            or any(sha256(path)!=digest for path,digest in cfg['runtime_files'].items())):
        raise ValueError('FROZEN_EXECUTION_CONFIG')
    source = spec['source']
    pin = verify_source(source['root'], spec['episode'], source['catalog'], source['registry'])
    if pin['catalog_sha256'] != source['catalog_sha256'] or pin['task'] != source['task']:
        raise ValueError('FROZEN_CATALOG_CHANGED')
    if contract['binding'] != {
        'family': family, 'catalog_sha256': source['catalog_sha256'], 'root': pin['root'],
        'episode': spec['episode'], 'event': spec['event'], 'seed': spec['seed'],
        'execution_sha256': fingerprint(cfg),
    }:
        raise ValueError('PHYSICAL_CONTRACT_IDENTITY')
    if not contract['evidence']:
        raise ValueError('MISSING_PHYSICAL_EVIDENCE')
    for entry in contract['evidence']:
        if sha256(entry['path']) != entry['sha256']:
            raise ValueError('PHYSICAL_EVIDENCE_HASH_MISMATCH')
    root = Path(pin['root'])
    df = pd.read_parquet(root / pin['parquet'], columns=[
        'episode_index','subtask_idx','annotation.human.subtask_stage','annotation.human.subtask_name'])
    if (len(df)!=pin['episode_metadata']['length'] or len(df)>cfg['max_frames']
            or set(df['episode_index'])!={spec['episode']} or not 0<=spec['event']<len(df)-1):
        raise ValueError('FROZEN_EPISODE_IDENTITY')
    stages, names, indices = annotations(root, df)
    with np.load(root / f"extras/episode_{spec['episode']:06d}/states.npz", allow_pickle=False) as data:
        states = data['states']
        if len(states)!=len(df):
            raise ValueError('FROZEN_STATE_COUNT')
        state_sha = hashlib.sha256(states[spec['event']].tobytes()).hexdigest()
        if cfg.get('execution_cadence') is not None:
            from rpcl_native_cadence import cadence_plan
            if cfg['execution_cadence'] != cadence_plan(states[:,0],cfg['execution_cadence']['native_timestep']):
                raise ValueError('FROZEN_SOURCE_CADENCE_MISMATCH')
    if contract['source_event_state_sha256'] != state_sha:
        raise ValueError('FROZEN_EVENT_STATE_MISMATCH')
    mutation = contract['mutation']
    keys = {'disturbance_type','object_name','joint_name','joint_value','joint_delta','delta_xyz',
            'delta_rpy_rad','remove_object','absolute_position','absolute_quat_wxyz','absolute_quat_xyzw'}
    if set(mutation)!=keys or mutation['disturbance_type']!=kind or not contract['role'] or not contract['object_bodies']:
        raise ValueError('FROZEN_MUTATION_SCHEMA')
    meta = json.loads((root / f"extras/episode_{spec['episode']:06d}/ep_meta.json").read_text())
    objects = {o['name'] for o in meta.get('object_cfgs', [])}
    native = None
    if family == 'D1':
        cert = contract['native_certificate']
        if sha256(cert['path']) != cert['sha256']:
            raise ValueError('NATIVE_CERTIFICATE_HASH_MISMATCH')
        native = json.loads(Path(cert['path']).read_text())
        if mutation['object_name'] not in objects or mutation['object_name'] != native['target_object']:
            raise ValueError('D1_TARGET_IDENTITY')
        validate_native_trace(native, pin)
    elif family == 'D2':
        if (mutation['object_name'] not in objects or mutation['object_name'] != contract['receiver']
                or contract['received_object'] not in objects-{contract['receiver']}):
            raise ValueError('D2_RECEIVER_IDENTITY')
    elif family == 'D3':
        if (mutation['object_name'] != contract['obstacle'] or contract['obstacle'] not in objects
                or not contract['task_critical_objects'] or
                not set(contract['task_critical_objects']) <= objects-{contract['obstacle']}):
            raise ValueError('D3_OBSTACLE_IDENTITY')
    elif family == 'D4':
        if (mutation['object_name'] is not None or mutation['joint_name'] != contract['access_joint'] or contract['held_object'] not in objects
                or not math.isfinite(mutation['joint_value']) or not contract['sweep_evidence']
                or set(contract['online_gate']) != {'axis','initial_angle_min','initial_angle_max','camera_rule'}):
            raise ValueError('D4_ACCESS_JOINT_CONTRACT')
    if family != 'D4':
        xyz = mutation['absolute_position']
        quat = mutation['absolute_quat_wxyz']
        if (mutation['joint_name'] is not None or mutation['remove_object'] or len(xyz)!=3
                or not all(math.isfinite(v) for v in xyz) or not contract['support_geom']
                or len(quat)!=4 or not np.isclose(np.linalg.norm(quat),1,atol=1e-6)
                or not 0 < contract['min_displacement_m'] <= contract['max_displacement_m']
                or not math.isfinite(contract['max_displacement_m'])):
            raise ValueError('POSE_OR_SUPPORT_CONTRACT')
    plan = plan_candidate(kind, stages, names, indices, spec['event'], pre=cfg['pre'], post=cfg['post'],
                          native=native, state_hash=state_sha)
    if plan['official_subtask_name'] != contract['subtask']:
        raise ValueError('FROZEN_SUBTASK_MISMATCH')
    if native is not None:
        validate_native(native, pin, spec['event'], state_sha,
                        (plan['subtask_start'],plan['subtask_end_exclusive']))
    return plan


def validate_rollout(spec, files, _done):
    """Reopen physical output and its journal before accepting or recovering it."""
    if spec['execution'].get('prefix_only',False):
        raise ValueError('PREFIX_IS_NOT_FULL_ROLLOUT')
    import numpy as np
    import h5py
    from rpcl_v2_artifacts import validated_contract

    md, digest, _ = validated_contract(files['full']['path'], evidence_only=True)
    v2 = md['generation_protocol_v2']
    plan = v2['plan']
    contract = spec['physical_contract']
    if (digest != files['full']['sha256'] or v2['execution_id'] != spec['execution_id']
            or md['episode_id'] != spec['rollout_id'] or plan['family'] != spec['family']
            or plan['event_transition'] != spec['event']
            or v2['provenance']['catalog_sha256'] != spec['source']['catalog_sha256']
            or Path(v2['provenance']['root']).resolve() != Path(spec['source']['root']).resolve()
            or v2['provenance']['episode_index'] != spec['episode']
            or md['replay']['mode'] != 'single_initial_reset_then_open_loop'):
        raise ValueError('ROLLOUT_FROZEN_IDENTITY')
    rows = [json.loads(line) for line in Path(files['journal']['path']).read_text().splitlines()]
    if (rows[0]['execution_id'] != spec['execution_id']
            or rows[0]['contract_sha256'] != v2['test_contract_sha256']
            or rows[0].get('simulation_seed') != spec['seed']):
        raise ValueError('JOURNAL_CONTRACT_BINDING')
    samples = [r for r in rows if 'interaction' in r]
    injections = [r['injection'] for r in rows if 'injection' in r]
    with h5py.File(files['full']['path'], 'r') as h:
        n = len(h['rgb'])
        protocol = spec['execution'].get('verification_protocol')
        if protocol is not None:
            from rpcl_verification_tail import validate_verification_tail
            validate_verification_tail(protocol, h)
    if (len(samples)!=n or any(s['interaction']['frame']!=i or s['reset'] is not (i==0)
                               for i,s in enumerate(samples))
            or not all(math.isfinite(s['interaction']['sim_time']) for s in samples)
            or not all(a['interaction']['sim_time']<b['interaction']['sim_time']
                       for a,b in zip(samples,samples[1:])) or len(injections)!=1):
        raise ValueError('ROLLOUT_CONTINUITY_OR_READBACK')
    if spec['execution'].get('execution_cadence') is not None:
        from rpcl_native_cadence import validate_cadence_evidence
        with h5py.File(files['full']['path'],'r') as full:
            validate_cadence_evidence(spec['execution']['execution_cadence'],rows,full['timestamps'][:])
        if v2.get('execution_cadence') != spec['execution']['execution_cadence']:
            raise ValueError('FULL_CADENCE_IDENTITY')
    injection, = injections
    pre = np.asarray(injection['pre_qpos']).reshape(-1)
    post = np.asarray(injection['measured_post_qpos']).reshape(-1)
    expected = np.asarray(injection['expected_post_qpos']).reshape(-1)
    if (not np.allclose(post,expected,rtol=0,atol=1e-8)
            or np.allclose(pre,post,rtol=0,atol=1e-10)):
        raise ValueError('INVALID_INJECTION_READBACK')
    # An interrupted postprocessing stage does not invalidate a complete physical full.
    before_readback = rows.index(next(r for r in rows if 'injection' in r))
    if sum('interaction' in r for r in rows[:before_readback]) != spec['event']+1:
        raise ValueError('JOURNAL_INJECTION_TIMING')
    if spec['family'] == 'D4':
        sweeps = [r['live_d4_sweep'] for r in rows[:before_readback] if 'live_d4_sweep' in r]
        camera = [r['live_d4_camera'] for r in rows[:before_readback] if 'live_d4_camera' in r]
        if (len(sweeps)!=1 or sweeps[0]['joint']!=contract['access_joint']
                or injection['joint']!=contract['access_joint']
                or not np.allclose(post,[contract['mutation']['joint_value']],rtol=0,atol=1e-8)
                or not sweeps[0]['conservative_arm_bowl_clearance_m']>=.025
                or sweeps[0]['angle_samples']<65
                or not np.isclose(sweeps[0]['start'],pre[0],rtol=0,atol=1e-8)
                or sweeps[0]['new_sampled_penetrations']
                or len(camera)!=1 or camera[0]['interior_changed_door_pixels']<64
                or camera[0]['visible_door_pixels']<64):
            raise ValueError('D4_ONLINE_GEOMETRY_REQUIRED')
    else:
        geometry = [r for r in rows[:before_readback] if 'live_geometry' in r]
        if (len(geometry)!=1 or geometry[0]['live_geometry']['status']!='GEOMETRY_COVERED'
                or not geometry[0]['clearance_lower_bound_m']>=.025
                or not -.001<=geometry[0]['support_bottom_offset_m']<=.001
                or (spec['family']=='D3' and not geometry[0]['arm_distance_m']<=.30)
                or md['event']['object_name']!=contract['mutation']['object_name']
                or post.shape!=(7,) or pre.shape!=(7,)
                or not contract['min_displacement_m']<=np.linalg.norm(post[:3]-pre[:3])<=contract['max_displacement_m']
                or not np.allclose(
                    post[:3],contract['mutation']['absolute_position'],rtol=0,atol=1e-8)):
            raise ValueError('ONLINE_POSE_GEOMETRY_REQUIRED')


def stage_outputs(stage, directory, spec):
    names = {
        'rollout': {'full': 'full.hdf5', 'journal': 'execution.jsonl'},
        'telemetry': {'telemetry': 'telemetry.json', 'pi': 'pi.json'},
        'window': {'window': 'window.hdf5', 'mapping': 'window.mapping.json'},
        'video': {'video': 'full.mp4'},
        'pending_archive': {'manifest': 'review_manifest.json'},
    }
    if stage=='rollout':
        stem=f"episode_{spec['episode']:06d}"
        folder=directory/spec['source']['task']
        return {'full':folder/f'{stem}.hdf5','journal':folder/f'{stem}.telemetry.jsonl'}
    return {key: directory / filename for key, filename in names[stage].items()}


def journal_samples(done):
    path = Path(done['rollout']['journal']['path'])
    return [row for row in map(json.loads, path.read_text().splitlines()) if 'interaction' in row]


def pending_index(spec, done, *, include_release=True):
    pending = {'schema_version':'rpcl-pending/1.0', 'status':'PENDING_INDEPENDENT_QA',
               'execution_id':spec['execution_id'], 'event_transition':spec['event'],
               'artifacts':{key:value for stage in STAGES[:-1] for key,value in done[stage].items()}}
    if not include_release:
        # Recovery of an already written historical engineering manifest must
        # not relabel it or require rerunning its physical trajectory.
        return pending
    from disturbance_release_contract_v1 import inspect_hdf5, build_sidecar
    import h5py

    full_path = done['rollout']['full']['path']
    with h5py.File(full_path, 'r') as full:
        raw = full['metadata_json'][()]
        recorded = json.loads(raw.decode() if isinstance(raw, bytes) else raw)
    plan = recorded.get('generation_protocol_v2', {}).get('plan', {})
    segments = None
    if all(k in plan for k in ('subtask_start', 'subtask_end_exclusive', 'official_stage')):
        # These are the frozen official planner fields already bound by
        # validate_rollout, not a guess about numeric HDF annotation codes.
        segments = [{'start': plan['subtask_start'],
                     'end_exclusive': plan['subtask_end_exclusive'],
                     'stage': plan['official_stage'],
                     'name': plan.get('official_subtask_name')}]
    inspection = inspect_hdf5(full_path, source_subtasks=segments)
    # These fields describe the current engineering stage. Completing the five
    # artifact stages does not invent independent readback, dedup or a split.
    source = spec.get('source', {})
    identity = {
        'execution_id': spec['execution_id'], 'task': source.get('task'),
        'family': spec['family'], 'episode': spec.get('episode'),
        'canonical_parent': spec.get('parent_source_id'),
        'full_sha256': done['rollout']['full']['sha256'],
        'source_sha256': source.get('catalog_sha256'),
        'full_completion': 'PASS',
        'independent_readback': 'PENDING', 'content_dedup': 'PENDING',
        'split': 'SPLIT_UNASSIGNED', 'scope': 'PENDING_ARCHIVE',
        'source_sha256_semantics': 'catalog identity; episode membership requires separate validation',
    }
    release = build_sidecar(inspection, identity)
    pending['disturbance_release'] = release
    return pending


def execute_stage(stage, spec, directory, done, *, allow_real=False, lease=None, launcher=None):
    """Built-in stage handlers, with a separately released pinned family worker."""
    import os
    import subprocess
    import sys
    from rpcl_phase_b import preflight_space
    from rpcl_runtime_evidence import write_json
    from rpcl_v2_artifacts import extract_window
    from rpcl_pi import VERSION

    cfg = spec['execution']
    preflight_space(directory, cfg['reserved_bytes'] if stage=='rollout' else 0,
                    cfg['low_watermark_bytes'])
    paths = stage_outputs(stage,directory,spec)
    if stage=='rollout':
        if not allow_real:
            raise PermissionError('REAL_EXECUTION_NOT_RELEASED')
        contract_path = directory/'job.json'
        write_json(contract_path,spec)
        if sha256(cfg['worker'])!=cfg['worker_sha256']:
            raise ValueError('FROZEN_WORKER_CHANGED')
        entry = cfg['worker']
        env = dict(os.environ, MUJOCO_GL=cfg['renderer'])
        if launcher is not None:
            entry = launcher['path']
            if sha256(entry) != launcher['sha256']:
                raise ValueError('REPLAY_LAUNCHER_HASH_MISMATCH')
            env['RPCL_REPLAY_CONFIG'] = canonical(launcher['config'])
        with (directory/'worker.log').open('xb') as stream:
            # subprocess.run kills and reaps the direct child on timeout.
            # The pinned worker must not spawn detached physics children.
            completed = subprocess.run([sys.executable,'-B',entry,str(contract_path),str(directory)],
                                       stdout=stream,stderr=subprocess.STDOUT,check=False,
                                       timeout=cfg['timeout_seconds'],pass_fds=() if lease is None else (lease,),
                                       env=env)
        if completed.returncode:
            raise RuntimeError(f'ROLLOUT_WORKER_EXIT:{completed.returncode}')
    elif stage=='telemetry':
        samples=journal_samples(done)
        write_json(paths['telemetry'],dict(clock='host_monotonic_elapsed',
                   coordinate_frames={'sim_body':'world position and wxyz orientation',
                                      'qpos_qvel':'native model coordinates',
                                      'contact':'native geom IDs and signed distance'},samples=samples))
        write_json(paths['pi'],dict(schema_version=VERSION,full_sha256=done['rollout']['full']['sha256'],
                   telemetry_sha256=sha256(paths['telemetry']),events=[],transitions=[
                       dict(physical_inconsistency_raw=-1,label_evidence_valid=False,
                            unknown_reason='uncalibrated',predicate_id=None,provenance=None,continuity_id=None)
                       for _ in samples[1:]]))
    elif stage=='window':
        extract_window(done['rollout']['full']['path'],paths['window'],evidence_only=True)
    elif stage=='video':
        from d3_streaming_io import encode_video_from_hdf5
        encode_video_from_hdf5(Path(done['rollout']['full']['path']),paths['video'],cfg['fps'],1)
    elif stage=='pending_archive':
        write_json(paths['manifest'],pending_index(spec,done))
    return paths, {'output_bytes':sum(p.stat().st_size for p in paths.values())}


def validate_stage(stage, spec, files, done):
    import h5py
    import numpy as np
    import subprocess
    from rpcl_pi import validate
    from rpcl_v2_artifacts import FRAME_KEYS, TRANSITION_KEYS, metadata

    if stage=='rollout':
        validate_rollout(spec,files,done)
    elif stage=='telemetry':
        telemetry=json.loads(Path(files['telemetry']['path']).read_text())
        samples=journal_samples(done)
        pi=json.loads(Path(files['pi']['path']).read_text())
        if (telemetry['samples']!=samples or pi['full_sha256']!=done['rollout']['full']['sha256']
                or pi['telemetry_sha256']!=files['telemetry']['sha256']):
            raise ValueError('TELEMETRY_OR_PI_HASH_BINDING')
        if any(row['physical_inconsistency_raw']!=-1 for row in validate(pi,len(samples))):
            raise ValueError('UNREVIEWED_PI_LABEL')
    elif stage=='window':
        mapping=json.loads(Path(files['mapping']['path']).read_text())
        with h5py.File(done['rollout']['full']['path'],'r') as full, h5py.File(files['window']['path'],'r') as window:
            plan=metadata(full)['generation_protocol_v2']['plan']
            a,b=plan['frame_start'],plan['frame_end_exclusive']
            inside=metadata(window)['source_event_window']
            for record in (mapping,inside):
                if (record['full_sha256']!=done['rollout']['full']['sha256']
                        or record['source_frame_start_inclusive']!=a
                        or record['source_frame_end_exclusive']!=b
                        or record['source_event_transition']!=spec['event']):
                    raise ValueError('WINDOW_FROZEN_MAPPING')
            if mapping['window_sha256']!=files['window']['sha256'] or set(full)!=set(window):
                raise ValueError('WINDOW_HASH_OR_FIELDS')
            for key in set(full) & (FRAME_KEYS|TRANSITION_KEYS):
                end=b if key in FRAME_KEYS else b-1
                if len(window[key])!=end-a or any(
                        not np.array_equal(full[key][i],window[key][i-a]) for i in range(a,end)):
                    raise ValueError('WINDOW_SLICE_MISMATCH:'+key)
    elif stage=='video':
        command=['ffprobe','-v','error','-select_streams','v:0','-count_frames',
                 '-show_entries','stream=nb_read_frames,width,height','-of','json',files['video']['path']]
        stream, = json.loads(subprocess.check_output(command,timeout=60))['streams']
        with h5py.File(done['rollout']['full']['path'],'r') as full:
            if (int(stream['nb_read_frames']),stream['height'],stream['width'])!=full['rgb'].shape[:3]:
                raise ValueError('VIDEO_FRAME_COUNT_OR_SIZE')
    elif stage=='pending_archive':
        manifest = json.loads(Path(files['manifest']['path']).read_text())
        if manifest != pending_index(spec, done, include_release='disturbance_release' in manifest):
            raise ValueError('PENDING_MANIFEST_BINDING')


def advance_frozen(ledger, job, stage, *, trusted_contracts, allow_real=False, max_attempts=2, launcher=None):
    """Orchestrate one frozen stage. Archived outputs are reconciled before running."""
    if stage not in STAGES:
        raise ValueError('INVALID_STAGE')
    def recover(spec, directory, _done):
        paths=stage_outputs(stage,directory,spec)
        return paths if all(path.is_file() for path in paths.values()) else None
    return ledger.advance(job,stage,admit=lambda spec:admit_frozen(spec,trusted_contracts),
                          execute=lambda spec,directory,done,lease:execute_stage(
                              stage,spec,directory,done,allow_real=allow_real,lease=lease,launcher=launcher),
                          recover=recover,validate=lambda spec,files,done:validate_stage(
                              stage,spec,files,done),max_attempts=max_attempts)
