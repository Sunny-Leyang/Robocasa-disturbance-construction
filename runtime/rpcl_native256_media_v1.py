"""Direct native square capture and frozen canonical preprocessing.

No simulator stepping, actions, Source pixels, or physical visibility thresholds.
QA keeps its original wide direct-render projection. Canonical pixels come only
from this same-state 256 capture, never from resizing an old wide frame.
"""
from __future__ import annotations

import hashlib
import copy
import json
import math
from pathlib import Path

import numpy as np

VERSION = 'rpcl-native256-media/1'
NATIVE_HW = (256, 256)
CANONICAL_HW = (368, 640)
QA_HW = (368, 640)
SCALE = 368 / 256
PIXEL_A = np.array([[SCALE, 0, 136 + (SCALE-1)/2],
                    [0, SCALE, (SCALE-1)/2], [0, 0, 1]], dtype=np.float64)
FRAME_DATASETS = {
    'rgb_native256', 'rgb_qa_wide', 'media_pts', 'media_video_frame_index', 'media_action_index',
    'camera_intrinsics_native256', 'camera_intrinsics_canonical',
    'camera_intrinsics_qa', 'camera_world_from_gl', 'camera_cv_from_world',
    'camera_fovy_degrees', 'native_render_sha256', 'native_render_state_sha256',
    'media_capture_records_json',
}


def require(value, reason):
    if not value:
        raise ValueError(reason)


def digest(array):
    return hashlib.sha256(np.ascontiguousarray(array).tobytes()).hexdigest()


def physical_semantics_sha256(physical):
    value = copy.deepcopy(physical)
    value.get('binding', {}).pop('execution_sha256', None)
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                    allow_nan=False).encode()).hexdigest()


def make_frozen_media_contract(*, family, camera, roles, role_evidence,
                               physical_contract, frames, fps=20.):
    """Factory supplies already verified roles; this function never selects roles."""
    require(family in ('D1','D2','D3','D4') and frames >= 2, 'MEDIA_FAMILY_OR_FRAMES')
    require(isinstance(roles, dict) and roles and role_evidence.get('sha256')
            and role_evidence.get('path'), 'FROZEN_ROLE_EVIDENCE_REQUIRED')
    require(all(isinstance(k,str) and isinstance(v,list) and v
                and all(isinstance(name,str) and name for name in v) for k,v in roles.items()),
            'EXPLICIT_ROLE_BODY_NAMES_REQUIRED')
    return dict(schema='RPCL_NATIVE256_FROZEN_MEDIA_CONTRACT/1', family=family,
        frames=int(frames), camera=camera, roles=roles, role_evidence=role_evidence,
        physical_semantics_sha256=physical_semantics_sha256(physical_contract),
        render=media_contract(camera,fps),
        source_of_roles='APPROVED_TASK_PHYSICAL_CONTRACT_AND_PINNED_ROLE_EVIDENCE',
        native_visibility_scientific_threshold=None, supervision_ready=False,training_release_ready=False)


def load_frozen_media_contract(binding, physical_contract=None):
    require(isinstance(binding,dict) and set(binding)=={'path','sha256'}, 'MEDIA_EXECUTION_BINDING_REQUIRED')
    path=Path(binding['path']).resolve(strict=True)
    require(hashlib.sha256(path.read_bytes()).hexdigest()==binding['sha256'], 'FROZEN_MEDIA_CONTRACT_CHANGED')
    value=json.loads(path.read_text())
    require(value['schema']=='RPCL_NATIVE256_FROZEN_MEDIA_CONTRACT/1'
            and value['roles'] and value['supervision_ready'] is value['training_release_ready'] is False,
            'FROZEN_MEDIA_CONTRACT_SCHEMA')
    evidence=Path(value['role_evidence']['path']).resolve(strict=True)
    require(hashlib.sha256(evidence.read_bytes()).hexdigest()==value['role_evidence']['sha256'],
            'FROZEN_MEDIA_ROLE_EVIDENCE_CHANGED')
    for extra in value['role_evidence'].values():
        if isinstance(extra,dict) and 'path'in extra and 'sha256'in extra:
            dependency=Path(extra['path']).resolve(strict=True)
            require(hashlib.sha256(dependency.read_bytes()).hexdigest()==extra['sha256'],
                    'FROZEN_MEDIA_ROLE_ADDITIONAL_EVIDENCE_CHANGED')
    if physical_contract is not None:
        require(value['physical_semantics_sha256']==physical_semantics_sha256(physical_contract),
                'MEDIA_PHYSICAL_ROLE_CONTRACT_CHANGED')
    require(value['render']==media_contract(value['camera'],value['render']['fps']),
            'FROZEN_RENDER_PREPROCESS_CHANGED')
    return value


def bind_args_from_job(args, job):
    binding=job['execution'].get('native_media_contract')
    value=load_frozen_media_contract(binding, job['physical_contract'])
    require(value['family']==job['family'] and value['camera']==job['execution']['camera']
            and value['frames']==job['execution']['max_frames'], 'MEDIA_JOB_SCOPE_CHANGED')
    args.native_media_binding=binding
    args.native_media_contract=value
    args.native_media_roles=value['roles']
    return value


def bind_worker_native_args(args, job):
    if not getattr(args,'prefix_only',False):
        bind_args_from_job(args,job)
    return args


def patch_worker_native_media(source, job_name='spec'):
    """Only bind the existing replay call's args; retain Task physical functions."""
    import ast
    tree=ast.parse(source)
    changed=0
    class Binder(ast.NodeTransformer):
        def visit_Call(self,node):
            nonlocal changed
            self.generic_visit(node)
            is_replay=(isinstance(node.func,ast.Name)and node.func.id=='replay_and_inject')or(
                isinstance(node.func,ast.Attribute)and node.func.attr=='replay_and_inject')
            if is_replay:
                require(len(node.args)>=3 and isinstance(node.args[2],ast.Name),
                        'WORKER_REPLAY_ARGS_BINDING_ANCHOR')
                node.args[2]=ast.Call(func=ast.Name(id='bind_worker_native_args',ctx=ast.Load()),
                    args=[node.args[2],ast.Name(id=job_name,ctx=ast.Load())],keywords=[])
                changed+=1
            return node
    Binder().visit(tree)
    require(changed==1,'EXACTLY_ONE_ORIGINAL_REPLAY_CALL_REQUIRED')
    position=0
    for i,node in enumerate(tree.body):
        if ((i==0 and isinstance(node,ast.Expr) and isinstance(node.value,ast.Constant)
                and isinstance(node.value.value,str)) or
                (isinstance(node,ast.ImportFrom)and node.module=='__future__')):
            position=i+1
        else:break
    tree.body.insert(position,ast.ImportFrom(module='rpcl_native256_media_v1',
                                    names=[ast.alias(name='bind_worker_native_args')],level=0))
    ast.fix_missing_locations(tree)
    result=ast.unparse(tree)+'\n'
    compile(result,'native_media_bound_worker.py','exec')
    return result


def canonical_from_native(native):
    import cv2

    native = np.asarray(native)
    require(native.shape == (256, 256, 3) and native.dtype == np.uint8,
            'DIRECT_NATIVE256_UINT8_REQUIRED_NOT_WIDE_RESIZE')
    square = cv2.resize(native, (368, 368), interpolation=cv2.INTER_AREA)
    canonical = np.zeros((368, 640, 3), dtype=np.uint8)
    canonical[:, 136:504] = square
    return canonical


def intrinsics(fovy, height, width):
    require(math.isfinite(float(fovy)) and 0 < fovy < 180, 'INVALID_CAMERA_FOV')
    focal = .5 * height / math.tan(math.radians(float(fovy))/2)
    # Pixel-center convention; half-pixel resize mapping is explicit above.
    return np.array([[focal, 0, (width-1)/2], [0, focal, (height-1)/2], [0, 0, 1]], dtype=np.float64)


def state_fingerprint(env):
    parts = [np.asarray(env.sim.get_state().flatten(), dtype=np.float64)]
    for name in ('qacc_warmstart', 'ctrl'):
        if hasattr(env.sim.data, name):
            parts.append(np.asarray(getattr(env.sim.data, name), dtype=np.float64).reshape(-1))
    return digest(np.concatenate(parts))


def camera_geometry(env, camera):
    model, data = env.sim.model, env.sim.data
    cid = int(model.camera_name2id(camera))
    require(cid >= 0, 'CAMERA_NAME_NOT_FOUND')
    fovy = float(model.cam_fovy[cid])
    orthographic = getattr(model,'cam_orthographic',None)
    require(orthographic is not None and not bool(orthographic[cid]),
            'ONLY_EXPLICIT_PERSPECTIVE_CAMERA_SUPPORTED')
    # Nonstandard calibrated/sensor cameras require their exact lens model.
    sensor = getattr(model, 'cam_sensorsize', None)
    intrinsic = getattr(model, 'cam_intrinsic', None)
    require(sensor is None or not np.any(np.asarray(sensor[cid]) != 0),
            'SENSOR_CAMERA_NEEDS_EXPLICIT_PROJECTION_ADAPTER')
    # MuJoCo3.3.1 stores nonzero default cam_intrinsic even in fovy mode.
    # Its physical-sensor projection is activated by cam_sensorsize, not by
    # these unused defaults alone (verified against CPU mjv scene frusta).
    require(intrinsic is None or np.isfinite(np.asarray(intrinsic[cid])).all(),
            'INVALID_CAMERA_INTRINSIC_METADATA')
    rotation = np.asarray(data.cam_xmat[cid], dtype=np.float64).reshape(3, 3)
    position = np.asarray(data.cam_xpos[cid], dtype=np.float64)
    world_from_gl = np.eye(4)
    world_from_gl[:3, :3] = rotation
    world_from_gl[:3, 3] = position
    cv_from_world = np.eye(4)
    cv_from_world[:3, :3] = np.diag([1., -1., -1.]) @ rotation.T
    cv_from_world[:3, 3] = -cv_from_world[:3, :3] @ position
    k_native = intrinsics(fovy, 256, 256)
    k_qa = intrinsics(fovy, 368, 640)
    k_canonical = PIXEL_A @ k_native
    require(np.allclose(k_canonical, k_qa, rtol=0, atol=1e-10),
            'NATIVE_CANONICAL_QA_SHARED_PROJECTION_MISMATCH')
    return dict(camera=camera, camera_id=cid, fovy=fovy,orthographic=False,
                projection='MUJOCO_FOVY_PINHOLE',
                projection_selection='PERSPECTIVE_AND_ZERO_SENSOR_SIZE_USE_FOVY',
                model_cam_intrinsic_inactive=None if intrinsic is None else np.asarray(intrinsic[cid]).tolist(),
                model_cam_sensorsize=None if sensor is None else np.asarray(sensor[cid]).tolist(),
                pixel_coordinates='TOP_LEFT_ORIGIN_INTEGER_PIXEL_CENTERS',
                camera_axes='MUJOCO_GL_FORWARD_MINUS_Z_UP_PLUS_Y_TO_CV_FORWARD_PLUS_Z_DOWN_PLUS_Y',
                native_vertical_flip='RAW_MUJOCO_RENDER_REVERSED_ROWS',
                intrinsics_native256=k_native.tolist(), intrinsics_qa=k_qa.tolist(),
                intrinsics_canonical=k_canonical.tolist(), world_from_gl=world_from_gl.tolist(),
                cv_from_world=cv_from_world.tolist(),
                qa_correspondence=dict(kind='SAME_RAYS_ONLY_WITHIN_NATIVE_FOV',
                    canonical_valid_roi_xyxy_half_open=[136, 0, 504, 368],
                    qa_matching_roi_xyxy_half_open=[136, 0, 504, 368],
                    qa_outside_native_fov='NOT_IN_CANONICAL_IMAGE',
                    pixel_rgb_equality_between_direct_qa_and_resampled_native='NOT_ASSUMED'))


def _role_coverage(env, camera, roles):
    """Record actual segmentation counts, without inventing a new pixel gate."""
    if not roles:
        return dict(status='UNKNOWN_ROLE_BINDING', roles={}, new_pixel_threshold=None)
    model = env.sim.model
    result = {}
    for role, names in roles.items():
        names = [names] if isinstance(names, str) else names
        roots = [int(model.body_name2id(name)) for name in names]
        require(all(x > 0 for x in roots), 'FROZEN_MEDIA_ROLE_BODY_NOT_FOUND:'+role)
        bodies = set(roots)
        for body in range(int(model.nbody)):
            ancestor = body
            while ancestor > 0:
                if ancestor in bodies:
                    bodies.add(body)
                    break
                ancestor = int(model.body_parentid[ancestor])
        geoms = np.flatnonzero(np.isin(np.asarray(model.geom_bodyid), list(bodies)))
        require(len(geoms) > 0, 'MEDIA_ROLE_HAS_NO_REAL_GEOMS:'+role)
        result[role] = dict(body_names=names, body_ids=roots, geom_ids=geoms.tolist())
    # Same frozen model/camera/state; MuJoCo segmentation IDs are (objtype,objid).
    for label, (height, width) in [('native256', NATIVE_HW), ('qa_wide', QA_HW)]:
        seg = np.asarray(env.sim.render(height=height, width=width, camera_name=camera,
                                        segmentation=True))[::-1]
        require(seg.shape == (height, width, 2), 'MUJOCO_SEGMENTATION_SHAPE')
        for role, evidence in result.items():
            mask = (seg[:, :, 0] == 5) & np.isin(seg[:, :, 1], evidence['geom_ids'])
            ys, xs = np.where(mask)
            evidence[label] = dict(visible_pixels=int(mask.sum()),
                bbox_xyxy_half_open=None if not len(xs) else
                    [int(xs.min()), int(ys.min()), int(xs.max()+1), int(ys.max()+1)])
            if label=='native256' and len(xs):
                corners=np.array([[xs.min(),ys.min(),1.],[xs.max(),ys.max(),1.]]).T
                evidence['native_bbox_pixel_centers_mapped_to_canonical']=(PIXEL_A@corners).T.tolist()
    return dict(status='REAL_SEGMENTATION_ROLE_COUNTS_RECORDED', roles=result,
                new_pixel_threshold=None,
                physical_visibility_gate='UNCHANGED_ORIGINAL_QA_WIDE_GATE_ONLY',
                native_visibility_scientific_gate='NOT_DEFINED_OR_INFERRED')


def render_sample(env, camera, source_frame, source_native_time, source_media_time,
                  video_fps, outgoing_action_index, *, roles=None, capture_roles=False, qa_sink=None):
    require(float(video_fps) > 0, 'INVALID_MEDIA_FPS')
    before = state_fingerprint(env)
    native_time = float(env.sim.data.time)
    geometry = camera_geometry(env, camera)
    native = np.asarray(env.sim.render(height=256, width=256, camera_name=camera))[::-1].copy()
    require(native.shape == (256, 256, 3) and native.dtype == np.uint8,
            'MUJOCO_DIRECT_NATIVE256_RENDER_REQUIRED')
    canonical = canonical_from_native(native)
    qa = np.asarray(env.sim.render(height=368, width=640, camera_name=camera))[::-1]
    require(qa.shape == (368, 640, 3) and qa.dtype == np.uint8, 'ORIGINAL_QA_VIEW_REQUIRED')
    if qa_sink is not None:
        qa_sink(qa)
    coverage = _role_coverage(env, camera, roles) if capture_roles else None
    after = state_fingerprint(env)
    require(before == after and native_time == float(env.sim.data.time),
            'MEDIA_RENDER_CHANGED_NATIVE_SIMULATION_STATE')
    record = dict(version=VERSION, capture_origin='MUJOCO_DIRECT_256_RENDER_V1',
        source_frame=int(source_frame), outgoing_action_index=int(outgoing_action_index),
        source_native_time=float(source_native_time), source_media_time=float(source_media_time),
        runtime_sim_time=native_time, video_frame_index=int(source_frame),
        media_pts=float(source_frame)/float(video_fps),
        native_shape_hwc=[256, 256, 3], canonical_shape_hwc=[368, 640, 3],
        qa_shape_hwc=[368, 640, 3], native_sha256=digest(native), qa_sha256=digest(qa),
        state_before_sha256=before, state_after_sha256=after,
        render_sim_time_before=native_time, render_sim_time_after=float(env.sim.data.time),
        geometry=geometry, role_coverage=coverage)
    return native, canonical, record


def media_contract(camera, fps):
    import cv2
    import importlib.metadata
    return dict(version=VERSION, kind='disturbed_native256_direct_with_derived_canonical',
        camera=camera, native_dataset='rgb_native256', canonical_dataset='rgb',
        native_shape_hwc=[256, 256, 3], canonical_shape_hwc=[368, 640, 3],
        native_capture='env.sim.render(height=256,width=256,camera_name); vertical_flip_to_top_left',
        native_source='SAME_DISTURBED_MUJOCO_EXECUTION_NOT_OFFICIAL_NOMINAL_NOT_RESIZED_WIDE',
        preprocessing=dict(version='native256_to_rpcl_canonical/1', operation='letterbox',
            interpolation='cv2.INTER_AREA', opencv_version=cv2.__version__,
            resize_hw=[368, 368], padding_tblr=[0, 0, 136, 136], padding_rgb=[0, 0, 0],
            pixel_center_mapping=PIXEL_A.tolist(), uint8_rounding='OPENCV_PINNED_BUILD'),
        software=dict(numpy=np.__version__,opencv=cv2.__version__,
                      mujoco=importlib.metadata.version('mujoco')),
        qa_view=dict(dataset='rgb_qa_wide',shape_hwc=[368, 640, 3], kind='ORIGINAL_DIRECT_WIDE_RENDER',
            thresholds='ORIGINAL_FROZEN_PHYSICAL_GATE_THRESHOLDS_UNCHANGED',
            full_fov_equal_to_native=False, shared_native_roi_xyxy_half_open=[136,0,504,368]),
        fps=float(fps), video_time='frame_index/fps; Source media/native clocks separate',
        official_source_media_equivalence='NOT_ESTABLISHED_BY_FRAME_COUNT_OR_SHAPE',
        implementation_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())


def write_media_records(h5, records):
    import h5py
    frames = len(h5['rgb'])
    require(len(records) == frames and 'rgb_native256' in h5 and 'rgb_qa_wide' in h5,
            'INCOMPLETE_NATIVE_MEDIA_RECORDS')
    values = {
        'media_pts': [r['media_pts'] for r in records],
        'media_video_frame_index': [r['video_frame_index'] for r in records],
        'media_action_index': [r['outgoing_action_index'] for r in records],
        'camera_intrinsics_native256': [r['geometry']['intrinsics_native256'] for r in records],
        'camera_intrinsics_canonical': [r['geometry']['intrinsics_canonical'] for r in records],
        'camera_intrinsics_qa': [r['geometry']['intrinsics_qa'] for r in records],
        'camera_world_from_gl': [r['geometry']['world_from_gl'] for r in records],
        'camera_cv_from_world': [r['geometry']['cv_from_world'] for r in records],
        'camera_fovy_degrees': [r['geometry']['fovy'] for r in records],
    }
    for key, value in values.items():
        h5.create_dataset(key, data=value, dtype='int64' if key.endswith('index') else 'float64')
    for key, field in [('native_render_sha256', 'native_sha256'),
                       ('native_render_state_sha256', 'state_before_sha256')]:
        h5.create_dataset(key, data=np.asarray([r[field] for r in records], dtype='S64'))
    h5.create_dataset('media_capture_records_json',
        data=[json.dumps(r, separators=(',', ':'), allow_nan=False) for r in records],
        dtype=h5py.string_dtype('utf-8'))
    h5.attrs['native256_media_contract'] = VERSION


def validate_hdf5_native_media(path_or_h5, expected_family=None, verify_pixels=True):
    import h5py
    own = not isinstance(path_or_h5, h5py.File)
    h = h5py.File(path_or_h5, 'r') if own else path_or_h5
    try:
        n = len(h['rgb'])
        require(tuple(h['rgb'].shape) == (n,368,640,3)
                and tuple(h['rgb_native256'].shape) == (n,256,256,3)
                and tuple(h['rgb_qa_wide'].shape) == (n,368,640,3), 'NATIVE_CANONICAL_DATASET_SHAPE')
        require(h.attrs.get('native256_media_contract') == VERSION, 'NATIVE_MEDIA_CAPTURE_CONTRACT_REQUIRED')
        for name in FRAME_DATASETS:
            require(name in h and len(h[name]) == n, 'NATIVE_MEDIA_FRAME_ALIGNMENT:'+name)
        md = h['metadata_json'][()]
        md = json.loads(md.decode() if isinstance(md, bytes) else md)
        contract = md.get('media_representation', {})
        require(contract.get('version') == VERSION
                and contract.get('native_source') == 'SAME_DISTURBED_MUJOCO_EXECUTION_NOT_OFFICIAL_NOMINAL_NOT_RESIZED_WIDE',
                'DIRECT_NATIVE_CAPTURE_PROVENANCE_REQUIRED')
        require(contract['preprocessing'] == media_contract(contract['camera'],contract['fps'])['preprocessing'],
                'CANONICAL_PREPROCESS_IMPLEMENTATION_CHANGED')
        require(contract.get('implementation_sha256') == hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                'MEDIA_IMPLEMENTATION_SHA_CHANGED')
        frozen = md.get('native_media_frozen_contract',{})
        require(frozen.get('camera')==contract['camera'] and frozen.get('roles')
                and frozen.get('render')==contract
                and load_frozen_media_contract(md.get('native_media_contract_binding'))==frozen,
                'FROZEN_MEDIA_ROLE_BINDING_REQUIRED')
        if expected_family is not None:
            require(frozen.get('family')==expected_family,'MEDIA_FAMILY_IDENTITY_CHANGED')
        original_frames=int(frozen['frames'])
        is_window=bool(md.get('source_event_window'))
        require(is_window or original_frames==n,'NATIVE_MEDIA_FULL_FRAME_COUNT_MISMATCH')
        if is_window:
            window=md['source_event_window']
            a,b=window['source_frame_start_inclusive'],window['source_frame_end_exclusive']
            require(0<=a<b<=original_frames and b-a==n
                    and np.array_equal(h['source_frame_index'][:],np.arange(a,b))
                    and window.get('full_sha256') and window.get('full_path'),
                    'NATIVE_MEDIA_WINDOW_PARENT_MAPPING')
        else:
            require(np.array_equal(h['source_frame_index'][:],np.arange(n)),
                    'NATIVE_MEDIA_FULL_SOURCE_FRAME_INDEX')
        event=(md.get('source_event_window')or{}).get('source_event_transition',
                md.get('event',{}).get('intervention_frame'))
        require(event is not None,'MEDIA_EVENT_IDENTITY_REQUIRED')
        roles = 0
        for i in range(n):
            record = h['media_capture_records_json'][i]
            record = json.loads(record.decode() if isinstance(record, bytes) else record)
            source_frame=int(h['source_frame_index'][i])
            expected_action=source_frame if source_frame<original_frames-1 else -1
            require(record['capture_origin'] == 'MUJOCO_DIRECT_256_RENDER_V1'
                    and record['source_frame'] == source_frame
                    and record['outgoing_action_index'] == expected_action
                    and record['geometry']['camera'] == contract['camera'], 'CAPTURE_SOURCE_ACTION_CAMERA_BINDING')
            require(record['state_before_sha256'] == record['state_after_sha256']
                    == h['native_render_state_sha256'][i].decode()
                    and record['render_sim_time_before'] == record['render_sim_time_after']
                    == float(h['runtime_sim_time'][i]), 'RENDER_MUST_NOT_CHANGE_PHYSICS')
            require(record['source_native_time'] == float(h['source_native_time'][i])
                    and record['source_media_time'] == float(h['timestamps'][i])
                    and record['media_pts'] == float(h['media_pts'][i])
                    == source_frame / contract['fps']
                    and int(h['media_video_frame_index'][i]) == source_frame
                    and int(h['media_action_index'][i]) == expected_action, 'MEDIA_NATIVE_SOURCE_CLOCK_MAP')
            geometry = record['geometry']
            k = intrinsics(geometry['fovy'],256,256)
            require(np.allclose(h['camera_intrinsics_native256'][i], k, rtol=0, atol=1e-10)
                    and np.allclose(h['camera_intrinsics_canonical'][i],PIXEL_A@k,rtol=0,atol=1e-10)
                    and np.allclose(h['camera_intrinsics_qa'][i],PIXEL_A@k,rtol=0,atol=1e-10),
                    'CAMERA_PROJECTION_MAPPING')
            world=np.asarray(geometry['world_from_gl'])
            expected_cv=np.eye(4);expected_cv[:3,:3]=np.diag([1.,-1.,-1.])@world[:3,:3].T
            expected_cv[:3,3]=-expected_cv[:3,:3]@world[:3,3]
            require(np.isfinite(world).all() and np.allclose(world[:3,:3].T@world[:3,:3],np.eye(3),rtol=0,atol=1e-10)
                    and np.allclose(h['camera_world_from_gl'][i],geometry['world_from_gl'],rtol=0,atol=0)
                    and np.allclose(h['camera_cv_from_world'][i],geometry['cv_from_world'],rtol=0,atol=0),
                    'CAMERA_EXTRINSIC_BINDING')
            require(float(h['camera_fovy_degrees'][i])==geometry['fovy']
                    and np.allclose(h['camera_cv_from_world'][i],expected_cv,rtol=0,atol=1e-10),
                    'MUJOCO_GL_TO_OPENCV_CAMERA_AXES')
            if verify_pixels:
                native = h['rgb_native256'][i]
                require(digest(native) == record['native_sha256'] == h['native_render_sha256'][i].decode(),
                        'NATIVE_CAPTURE_PIXELS_CHANGED')
                require(np.array_equal(h['rgb'][i],canonical_from_native(native)),
                        'CANONICAL_MUST_DERIVE_FROM_SAME_NATIVE_FRAME')
                require(digest(h['rgb_qa_wide'][i])==record['qa_sha256'],
                        'ORIGINAL_QA_WIDE_PIXELS_CHANGED')
            if int(event)-8<=source_frame<int(event)+9:
                coverage=record.get('role_coverage')or{}
                require(coverage.get('status')=='REAL_SEGMENTATION_ROLE_COUNTS_RECORDED'
                        and set(coverage.get('roles',{}))==set(frozen['roles']),
                        'EVENT_WINDOW_REAL_ROLE_SEGMENTATION_REQUIRED')
                for role,names in frozen['roles'].items():
                    evidence=coverage['roles'][role]
                    require(evidence['body_names']==names and evidence['geom_ids']
                            and all(isinstance(evidence[view]['visible_pixels'],int)
                                and evidence[view]['visible_pixels']>=0 for view in ('native256','qa_wide')),
                            'MEDIA_ROLE_SEGMENTATION_IDENTITY')
                roles+=1
        return dict(status=('NATIVE256_WINDOW_MEDIA_READBACK_PASS'if is_window else
                            'NATIVE256_MEDIA_INDEPENDENT_READBACK_PASS'), version=VERSION,
            frames=n, native256=True, canonical368x640=True, source_action_clock_camera_aligned=True,
            full_or_window='WINDOW_DERIVATIVE'if is_window else'FULL',
            exact_canonical_pixels_checked=bool(verify_pixels), role_coverage_recorded_frames=roles,
            native_visibility_threshold='NOT_NEWLY_DEFINED', expected_family=expected_family,
            supervision_ready=False, training_release_ready=False)
    finally:
        if own:
            h.close()


def record_video_time_mapping(hdf5_path, video_path, output_json=None):
    """Read actual encoded PTS, never infer equality from equal frame counts."""
    import fractions
    import subprocess
    import h5py
    video_path=Path(video_path).resolve(strict=True)
    command=['ffprobe','-v','error','-select_streams','v:0','-show_entries',
        'stream=width,height,time_base,r_frame_rate:frame=best_effort_timestamp,best_effort_timestamp_time',
        '-of','json',str(video_path)]
    reply=subprocess.run(command,capture_output=True,text=True,check=True,timeout=90)
    probe=json.loads(reply.stdout);stream,=probe['streams'];frames=probe['frames']
    tick=float(fractions.Fraction(stream['time_base']))
    require((stream['height'],stream['width'])==(368,640),'CANONICAL_VIDEO_RESOLUTION')
    with h5py.File(hdf5_path,'r')as h:
        require(len(frames)==len(h['rgb']),'VIDEO_NATIVE_FRAME_COUNT')
        md=h['metadata_json'][()];md=json.loads(md.decode()if isinstance(md,bytes)else md)
        fps=md['media_representation']['fps']
        pts=np.array([float(x['best_effort_timestamp_time'])for x in frames])
        require(np.isfinite(pts).all()and np.all(np.diff(pts)>0),'VIDEO_PTS_NONMONOTONIC')
        error=pts-pts[0]-np.arange(len(pts))/fps
        # A format/timebase quantization bound, not a physical tolerance change.
        require(float(np.max(np.abs(error)))<=tick+1e-6,'VIDEO_PTS_FRAME_MAPPING')
        mapping=[dict(video_frame=i,encoded_pts=int(frame['best_effort_timestamp']),
            encoded_pts_seconds=float(pts[i]),requested_relative_media_pts=i/fps,
            source_frame=int(h['source_frame_index'][i]),action_index=int(h['media_action_index'][i]),
            official_source_media_time=float(h['timestamps'][i]),
            source_native_time=float(h['source_native_time'][i]),
            runtime_sim_time=float(h['runtime_sim_time'][i]))for i,frame in enumerate(frames)]
    result=dict(schema='RPCL_ENCODED_VIDEO_TIME_MAPPING/1',status='CANONICAL_VIDEO_PTS_MAPPING_PASS',
        hdf5_path=str(Path(hdf5_path).resolve(strict=True)),video_path=str(video_path),
        camera=md['media_representation']['camera'],frames=len(frames),
        dataset='rgb',representation='DERIVED_CANONICAL_FROM_SAME_NATIVE256_CAPTURE',
        time_base=stream['time_base'],fps=fps,first_actual_pts=float(pts[0]),
        maximum_relative_pts_quantization_error_s=float(np.max(np.abs(error))),
        native_clock_equals_video_pts=False,source_media_equals_disturbed_video=False,
        mapping=mapping)
    if output_json is not None:
        with Path(output_json).open('x')as f:json.dump(result,f,indent=2,allow_nan=False)
    return result
