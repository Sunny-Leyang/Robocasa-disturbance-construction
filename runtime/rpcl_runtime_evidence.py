"""Evidence hooks for a separately authorized, single-rollout execution."""
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import random
import tempfile
import time

import h5py
import numpy as np

from rpcl_generation_v2 import sha256
from rpcl_phase_b import preflight_space, sync_directory
from rpcl_pi import TelemetryRecorder, VERSION


def write_json(path, payload):
    fd, temp = tempfile.mkstemp(prefix='.rpcl-evidence-', dir=path.parent)
    with os.fdopen(fd, 'w') as stream:
        json.dump(payload, stream, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.link(temp, path)
    os.unlink(temp)
    sync_directory(path.parent)


@contextmanager
def exclusive_hdf5(path):
    """Keep failed staging files and publish completed HDF5 without replacement."""
    fd, temp = tempfile.mkstemp(prefix='.rpcl-full-', suffix='.hdf5', dir=path.parent)
    os.close(fd)
    with h5py.File(temp, 'w') as handle:
        yield handle
    with open(temp, 'rb') as stream:
        os.fsync(stream.fileno())
    os.link(temp, path)
    os.unlink(temp)
    sync_directory(path.parent)


def validate_native_trace(certificate, pin):
    """Check the source-bound certificate's recorded first-touch evidence."""
    index = pin['episode_index']
    model = f'extras/episode_{index:06d}/model.xml.gz'
    first = certificate['first_native_contact_frame']
    frames = certificate['frames']
    target = set(certificate['target_collision_geom_ids'])
    gripper = set(certificate['gripper_collision_geom_ids'])
    if (certificate.get('source_model_sha256') != pin['files'][model]
            or not target or not gripper or target & gripper or first < 0
            or len(frames) != first + 1
            or any(row['frame'] != i or (i < first and row['contacts'])
                   for i, row in enumerate(frames))):
        raise ValueError('D1_NATIVE_TRACE_BINDING')
    for contact in frames[-1]['contacts']:
        g1, g2 = contact['geom1'], contact['geom2']
        if contact['signed_distance_m'] <= 0 and (
                (g1 in target and g2 in gripper) or (g2 in target and g1 in gripper)):
            return
    raise ValueError('D1_NATIVE_FIRST_TOUCH_MISSING')


def check_articulated_target(env, mutation):
    name = mutation['joint_name']
    if not name:
        return
    model, data = env.sim.model, env.sim.data
    joint = model.joint_name2id(name)
    if joint < 0 or int(model.jnt_type[joint]) not in (2, 3):
        raise ValueError('D4_EXPECTED_SCALAR_JOINT')
    before = float(np.asarray(data.get_joint_qpos(name)).item())
    requested = mutation['joint_value']
    after = float(requested if requested is not None else before + mutation['joint_delta'])
    if not math.isfinite(after):
        raise ValueError('D4_NONFINITE_TARGET')
    if bool(model.jnt_limited[joint]):
        lower, upper = model.jnt_range[joint]
        if not lower <= after <= upper:
            raise ValueError('D4_TARGET_OUTSIDE_NATIVE_RANGE')


class RuntimeEvidence:
    def __init__(self, output, protocol, args, frames):
        self.output = output
        self.plan = protocol['plan']
        path = Path(os.environ['RPCL_V2_SINGLE_TEST_CONTRACT'])
        digest = sha256(path)
        if digest != os.environ['RPCL_V2_SINGLE_TEST_CONTRACT_SHA256']:
            raise ValueError('TEST_CONTRACT_HASH_MISMATCH')
        contract = json.loads(path.read_text())
        pin = protocol['provenance']
        mutation_keys = ('disturbance_type', 'object_name', 'joint_name', 'joint_value',
                         'joint_delta', 'delta_xyz', 'delta_rpy_rad', 'remove_object',
                         'absolute_position', 'absolute_quat_wxyz', 'absolute_quat_xyzw')
        mutation = json.loads(json.dumps({key: getattr(args, key, None) for key in mutation_keys}))
        if (contract['catalog_sha256'] != pin['catalog_sha256']
                or contract['source_root'] != pin['root']
                or contract['episode_index'] != pin['episode_index']
                or contract['family'] != self.plan['family']
                or contract['event_transition'] != self.plan['event_transition']
                or contract['output_path'] != str(output.resolve())
                or contract['mutation'] != mutation or not contract['physical_role']
                or not contract['execution_id'] or args.no_rgb or args.before_contact
                or not 2 <= frames <= contract['max_frames']
                or not 0 < contract['max_seconds'] <= 3600
                or contract['low_watermark_bytes'] <= 0
                or contract['reserved_bytes'] <= 0
                or not math.isfinite(contract['max_event_source_state_l2'])
                or contract['max_event_source_state_l2'] < 0):
            raise ValueError('SINGLE_TEST_CONTRACT_MISMATCH')
        family = self.plan['family']
        if family in ('D1', 'D2', 'D3') and (not args.object_name or args.joint_name):
            raise ValueError('OBJECT_MUTATION_REQUIRED')
        if family == 'D4' and bool(args.object_name) == bool(args.joint_name):
            raise ValueError('D4_EXACT_MUTATION_TARGET_REQUIRED')
        if family == 'D1':
            cert = protocol['native_contact']
            cert_path = Path(os.environ['RPCL_V2_NATIVE_CONTACT'])
            if (cert['target_object'] != args.object_name
                    or contract['native_certificate_sha256'] != sha256(cert_path)
                    or cert != json.loads(cert_path.read_text())):
                raise ValueError('D1_TEST_CERTIFICATE_MISMATCH')
            validate_native_trace(cert, pin)
        self.native = protocol.get('native_contact') if family == 'D1' else None
        seed = contract.get('simulation_seed')
        if seed is not None and (type(seed) is not int or not 0 <= seed < 2**32):
            raise ValueError('INVALID_SIMULATION_SEED')
        self.contract = contract
        self.contract_sha256 = digest
        self.started = time.monotonic()
        self.recorder = TelemetryRecorder('host_monotonic_elapsed', {
            'sim_body': 'world position and wxyz orientation',
            'qpos_qvel': 'native model coordinates',
            'contact': 'native geom IDs and signed distance'})
        output.parent.mkdir(parents=True, exist_ok=True)
        preflight_space(output.parent, contract['reserved_bytes'], contract['low_watermark_bytes'])
        self.journal = output.with_suffix('.telemetry.jsonl')
        self.log({'contract_sha256': digest, 'execution_id': contract['execution_id'], 'simulation_seed': seed}, first=True)

    def log(self, row, first=False):
        with self.journal.open('x' if first else 'a') as stream:
            stream.write(json.dumps(row, allow_nan=False) + '\n')
            stream.flush()
            os.fsync(stream.fileno())

    def check(self):
        if time.monotonic() - self.started > self.contract['max_seconds']:
            raise TimeoutError('RPCL_TEST_DEADLINE')
        preflight_space(self.output.parent, 0, self.contract['low_watermark_bytes'])

    def observe(self, env, frame, reset, action):
        self.check()
        data = env.sim.data
        positions = np.asarray(data.body_xpos)
        orientations = np.asarray(data.body_xquat)
        contacts = [{'geom1': int(c.geom1), 'geom2': int(c.geom2), 'distance': float(c.dist)}
                    for c in data.contact[:data.ncon]]
        # Full body states permit later object/fixture resolution against the pinned model.
        def named_bodies(field):
            return {name: {'position': np.asarray(data.get_body_xpos(name)).tolist(),
                           'quaternion_wxyz': np.asarray(data.get_body_xquat(name)).tolist()}
                    for name in self.contract.get(field, [])} or None

        self.recorder.append(time.monotonic() - self.started,
                             objects=named_bodies('object_bodies'), fixtures=named_bodies('fixture_bodies'),
                             controller={'command': action.tolist() if action is not None else None,
                                         'previous_ctrl': np.asarray(data.ctrl).tolist(),
                                         'internal_goal': None},
                             contacts=contacts,
                             robot={'qpos': np.asarray(data.qpos).tolist(),
                                    'qvel': np.asarray(data.qvel).tolist(),
                                    'body_xpos': positions.tolist(), 'body_xquat': orientations.tolist()},
                             reset=reset, interaction={'frame': frame, 'sim_time': float(data.time),
                                                       'active_predicate': None,
                                                       'contact_sampling': 'control_boundary_only'})
        self.log(self.recorder.samples[-1])
        if self.native and frame <= self.plan['event_transition']:
            target = set(self.native['target_collision_geom_ids'])
            gripper = set(self.native['gripper_collision_geom_ids'])
            if not target or not gripper or target & gripper:
                raise ValueError('D1_CERTIFICATE_GEOM_SETS')
            for contact in contacts:
                g1, g2 = contact['geom1'], contact['geom2']
                if contact['distance'] <= 0 and (
                        (g1 in target and g2 in gripper) or (g2 in target and g1 in gripper)):
                    raise ValueError('D1_OBSERVED_EARLY_NATIVE_CONTACT')

    @contextmanager
    def seeded_execution(self):
        seed = self.contract.get('simulation_seed')
        if seed is None:
            yield
            return
        numpy_state, random_state = np.random.get_state(), random.getstate()
        np.random.seed(seed)
        random.seed(seed)
        try:
            yield
        finally:
            np.random.set_state(numpy_state)
            random.setstate(random_state)

    def reference_components(self, env, source):
        data = env.sim.data
        observed = np.asarray(env.sim.get_state().flatten())
        reference = np.asarray(source)
        nq, nv = len(data.qpos), len(data.qvel)
        if observed.shape != (1+nq+nv,) or reference.shape != observed.shape:
            self.log({'event_reference_components': 'UNSUPPORTED_STATE_LAYOUT'})
            return
        error = observed-reference
        self.log({'event_reference_components': {
            'actual_sim_time': float(observed[0]), 'source_sim_time': float(reference[0]),
            'qpos_l2': float(np.linalg.norm(error[1:1+nq])),
            'qvel_l2': float(np.linalg.norm(error[1+nq:]))}})

    def check_reference(self, distance):
        self.log({'pre_injection_source_state_l2': distance if math.isfinite(distance) else None})
        if not math.isfinite(distance) or distance > self.contract['max_event_source_state_l2']:
            raise ValueError('OPEN_LOOP_EVENT_STATE_DRIFT')

    def before_injection(self, env, distance):
        self.check_reference(distance)
        if self.plan['family'] == 'D4':
            check_articulated_target(env, self.contract['mutation'])

    def injection(self, event, env):
        before = np.asarray(event['pre_qpos'], dtype=float)
        expected = np.asarray(event['post_qpos'], dtype=float).reshape(-1)
        measured = np.asarray(env.sim.data.get_joint_qpos(event['joint_name']), dtype=float).reshape(-1)
        self.log({'injection': {'pre_qpos': before.tolist(), 'expected_post_qpos': expected.tolist(),
                                'measured_post_qpos': measured.tolist(), 'joint': event['joint_name']}})
        if np.allclose(before.reshape(-1), measured, rtol=0, atol=1e-10) or not np.allclose(
                expected, measured, rtol=0, atol=1e-8):
            raise ValueError('INJECTION_MUTATION_NOT_VERIFIED')

    def finish(self):
        telemetry = self.output.with_suffix('.telemetry.json')
        write_json(telemetry, self.recorder.snapshot())
        write_json(self.output.with_suffix('.pi.json'), {
            'schema_version': VERSION, 'full_sha256': sha256(self.output),
            'telemetry_sha256': sha256(telemetry), 'events': [],
            'transitions': [{'physical_inconsistency_raw': -1, 'label_evidence_valid': False,
                             'unknown_reason': 'uncalibrated', 'predicate_id': None,
                             'provenance': None, 'continuity_id': None}
                            for _ in self.recorder.samples[1:]]})
